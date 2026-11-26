from datetime import datetime, time
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .esquema import EXPECTED_HEADERS


class ValidationError(ValueError):
    """Error de estructura o datos con contexto accionable."""


def _money(value, row_number: int, column: str) -> Decimal:
    if pd.isna(value):
        raise ValidationError(f"Fila {row_number}: {column} no puede estar vacío")
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, time):
        return Decimal(str(value.hour * 3600 + value.minute * 60 + value.second)) / Decimal(86400)
    try:
        return Decimal(str(value))
    except (TypeError, ValueError):
        raise ValidationError(f"Fila {row_number}: {column} no es numérico: {value!r}") from None


def read_excel(path: str | Path) -> pd.DataFrame:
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
