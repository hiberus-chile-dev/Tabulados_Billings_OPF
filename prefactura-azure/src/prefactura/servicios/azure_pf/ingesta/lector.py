from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from .esquema import COLUMNAS_ORIGEN, DATE_FIELDS, DECIMAL_FIELDS, EXPECTED_HEADERS


class ValidationError(ValueError):
    """Error de estructura o datos con contexto accionable."""


CSV_DATE_ALIASES = {
    "ChangeStartDate": "ChargeStartDate",
    "ChangeEndDate": "ChargeEndDate",
}


def _money(value, row_number: int, column: str) -> Decimal:
    if pd.isna(value) or (isinstance(value, str) and not value.strip()):
        raise ValidationError(f"Fila {row_number}: {column} no puede estar vacío")
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, time):
        return Decimal(str(value.hour * 3600 + value.minute * 60 + value.second)) / Decimal(86400)
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"Fila {row_number}: {column} no es numérico: {value!r}") from None
    if not parsed.is_finite():
        raise ValidationError(f"Fila {row_number}: {column} no es un número finito")
    return parsed


def read_source(path: str | Path) -> pd.DataFrame:
    source = Path(path)
    if source.suffix.lower() == ".csv":
        return _read_csv(source)
    if source.suffix.lower() != ".xlsx":
        raise ValidationError("El archivo debe ser un .csv o .xlsx.")
    return _read_excel(source)


def read_excel(path: str | Path) -> pd.DataFrame:
    """Compatibilidad para callers existentes que leen el formato Excel."""
    return _read_excel(Path(path))


def _read_excel(path: Path) -> pd.DataFrame:
    frames: dict[str, pd.DataFrame] = {}
    sheet_names: list[str]
    with pd.ExcelFile(path) as workbook:
        sheet_names = workbook.sheet_names
        if not sheet_names:
            raise ValidationError("El archivo Excel no contiene hojas")
        for sheet in sheet_names:
            frame = pd.read_excel(workbook, sheet_name=sheet, nrows=0)
            if all(column in frame.columns for column in EXPECTED_HEADERS):
                frames[sheet] = pd.read_excel(workbook, sheet_name=sheet)

    source_sheet = next(
        (name for name in frames if name.casefold() == "datasource"),
        None,
    )
    if source_sheet is None:
        if len(frames) == 1:
            source_sheet = next(iter(frames))
        elif len(frames) > 1:
            raise ValidationError(
                "Se encontraron varias hojas con columnas de origen "
                f"({', '.join(frames)}); deja una sola hoja de datos o nómbrala 'datasource'."
            )
        else:
            raise ValidationError(
                "No se encontró una hoja con las columnas esperadas de Azure. "
                f"Hojas disponibles: {', '.join(sheet_names)}. "
                "Sube el archivo de origen, no el reporte generado."
            )

    frame = frames[source_sheet]
    missing = [column for column in EXPECTED_HEADERS if column not in frame.columns]
    if missing:
        raise ValidationError(f"Faltan columnas obligatorias: {', '.join(missing)}")
    frame = frame.loc[:, EXPECTED_HEADERS].copy()
    for column in ("CustomerId", "CustomerName", "Total"):
        if frame[column].isna().any():
            rows = [int(index) + 2 for index in frame.index[frame[column].isna()][:5]]
            raise ValidationError(f"Valores vacíos en {column}, filas: {rows}")
    frame["CustomerName"] = frame["CustomerName"].astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    for column in ("Subtotal", "TaxTotal", "Total"):
        frame[column] = [_money(value, int(index) + 2, column) for index, value in frame[column].items()]
    return frame


def _read_csv(path: Path) -> pd.DataFrame:
    try:
        frame = pd.read_csv(
            path,
            sep=",",
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )
    except (
        OSError,
        UnicodeError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ) as exc:
        raise ValidationError(f"No se pudo leer el CSV: {exc}") from exc

    renamed_columns = [
        CSV_DATE_ALIASES.get(str(column).strip(), str(column).strip())
        for column in frame.columns
    ]
    duplicates = sorted(
        name for name in set(renamed_columns) if renamed_columns.count(name) > 1
    )
    if duplicates:
        raise ValidationError(
            "Hay columnas duplicadas después de normalizar nombres: "
            + ", ".join(duplicates)
        )
    frame.columns = renamed_columns
    missing = [column for column in EXPECTED_HEADERS if column not in frame.columns]
    if missing:
        raise ValidationError(f"Faltan columnas obligatorias: {', '.join(missing)}")

    frame = frame.loc[:, EXPECTED_HEADERS].copy()
    frame = frame.loc[frame["ProductId"].str.startswith("DZH", na=False)].copy()
    if frame.empty:
        raise ValidationError(
            "El CSV no contiene registros cuyo ProductId comience con 'DZH'."
        )

    for column in ("CustomerId", "CustomerName", "Total"):
        empty = frame[column].isna() | frame[column].str.strip().eq("")
        if empty.any():
            rows = [int(index) + 2 for index in frame.index[empty][:5]]
            raise ValidationError(f"Valores vacíos en {column}, filas: {rows}")
    frame["CustomerName"] = (
        frame["CustomerName"].astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    )
    frame = frame.replace(r"^\s*$", pd.NA, regex=True)
    for _, header, attribute in COLUMNAS_ORIGEN:
        if attribute in DECIMAL_FIELDS:
            frame[header] = [
                _money(value, int(index) + 2, header)
                if not pd.isna(value)
                else None
                for index, value in frame[header].items()
            ]
        if attribute in DATE_FIELDS:
            frame[header] = [
                _parse_source_date(value, int(index) + 2, header)
                for index, value in frame[header].items()
            ]
    return frame


def _parse_source_date(value: str, row_number: int, column: str):
    if pd.isna(value):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%d-%m-%Y").date()
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError as exc:
        raise ValidationError(
            f"Fila {row_number}: {column} debe tener formato dd-mm-yyyy o ISO 8601."
        ) from exc
