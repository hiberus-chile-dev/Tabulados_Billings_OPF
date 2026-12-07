from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from io import BytesIO
import math
import re
import unicodedata
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


class McaValidationError(ValueError):
    pass


@dataclass(frozen=True)
class McaSourceRow:
    sheet_name: str
    row_number: int
    service_period: str | None
    transaction_type: str | None
    amount_usd: float
    source_data: dict[str, object]


@dataclass(frozen=True)
class McaWorkbook:
    sheet_name: str
    rows: list[McaSourceRow]


def _normalize_header(value: object) -> str:
    text = str(value or "").strip().upper()
    text = text.replace("Ã‰", "E")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^A-Z0-9]+", " ", text).strip()


def _is_charge_header(value: object) -> bool:
    return _normalize_header(value) in {
        "CHARGES CREDITS",
        "CARGOS O CREDITOS",
        "CARGOS CREDITOS",
    }


def _is_currency_header(value: object) -> bool:
    normalized = _normalize_header(value)
    return normalized in {
        "CHARGES CREDITS CURRENCY",
        "CARGOS O CREDITOS CURRENCY",
        "CARGOS CREDITOS CURRENCY",
    }


def _parse_amount(value: object, sheet_name: str, row_number: int) -> float:
    if isinstance(value, bool) or value is None:
        raise McaValidationError(
            f"{sheet_name}!fila {row_number}: CHARGES/CREDITS debe contener un importe."
        )
    if isinstance(value, (int, float)):
        amount = float(value)
    elif isinstance(value, Decimal):
        amount = float(value)
    elif isinstance(value, str):
        text = value.strip().upper().replace("\u00a0", "").replace(" ", "")
        text = text.replace("USD", "").replace("$", "")
        if not text:
            raise McaValidationError(
                f"{sheet_name}!fila {row_number}: CHARGES/CREDITS está vacío."
            )
        if "," in text:
            if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+),\d+", text):
                raise McaValidationError(
                    f"{sheet_name}!fila {row_number}: importe USD inválido "
                    f"{value!r}; se esperaba formato 1.234,56."
                )
            text = text.replace(".", "").replace(",", ".")
        elif "." in text:
            if not re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+", text):
                raise McaValidationError(
                    f"{sheet_name}!fila {row_number}: importe USD inválido "
                    f"{value!r}; se esperaba punto de miles y coma decimal."
                )
            text = text.replace(".", "")
        elif not re.fullmatch(r"[+-]?\d+", text):
            raise McaValidationError(
                f"{sheet_name}!fila {row_number}: importe USD inválido {value!r}."
            )
        try:
            amount = float(Decimal(text))
        except InvalidOperation as exc:
            raise McaValidationError(
                f"{sheet_name}!fila {row_number}: importe USD inválido {value!r}."
            ) from exc
    else:
        raise McaValidationError(
            f"{sheet_name}!fila {row_number}: tipo de importe no soportado."
        )

    if not math.isfinite(amount):
        raise McaValidationError(
            f"{sheet_name}!fila {row_number}: el importe debe ser finito."
        )
    return amount


def _json_value(value: object) -> object:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _source_headers(header_cells) -> list[str]:
    headers: list[str] = []
    seen: set[str] = set()
    for index, cell in enumerate(header_cells, start=1):
        base_name = str(cell.value).strip() if cell.value is not None else ""
        if not base_name:
            base_name = f"Columna {index}"
        name = base_name
        suffix = 2
        while name in seen:
            name = f"{base_name} ({suffix})"
            suffix += 1
        seen.add(name)
        headers.append(name)
    return headers


def _find_candidates(workbook):
    candidates = []
    for worksheet in workbook.worksheets:
        header_rows = worksheet.iter_rows(
            min_row=1,
            max_row=min(worksheet.max_row, 30),
        )
        for row_number, header_cells in enumerate(header_rows, start=1):
            headers = [cell.value for cell in header_cells]
            amount_columns = [
                index + 1
                for index, value in enumerate(headers)
                if _is_charge_header(value)
            ]
            if len(amount_columns) > 1:
                raise McaValidationError(
                    f"La hoja {worksheet.title!r} contiene más de una columna "
                    "CHARGES/CREDITS."
                )
            if amount_columns:
                currency_columns = [
                    index + 1
                    for index, value in enumerate(headers)
                    if _is_currency_header(value)
                ]
                if len(currency_columns) > 1:
                    raise McaValidationError(
                        f"La hoja {worksheet.title!r} contiene más de una "
                        "columna de moneda CHARGES/CREDITS."
                    )
                service_columns = [
                    index + 1
                    for index, value in enumerate(headers)
                    if _normalize_header(value)
                    in {"SERVICE PERIOD UTC", "PERIODO DE SERVICIO UTC"}
                ]
                transaction_columns = [
                    index + 1
                    for index, value in enumerate(headers)
                    if _normalize_header(value)
                    in {"TRANSACTION TYPE", "TIPO DE TRANSACCION"}
                ]
                candidates.append(
                    (
                        worksheet,
                        row_number,
                        amount_columns[0],
                        currency_columns[0] if currency_columns else None,
                        service_columns[0] if service_columns else None,
                        transaction_columns[0] if transaction_columns else None,
                    )
                )
    return candidates


def read_mca_workbook(content: bytes) -> McaWorkbook:
    try:
        workbook = load_workbook(BytesIO(content), data_only=False, read_only=True)
    except (BadZipFile, InvalidFileException, OSError) as exc:
        raise McaValidationError("El archivo no es un XLSX válido.") from exc

    try:
        candidates = _find_candidates(workbook)
        if not candidates:
            raise McaValidationError(
                "No se encontró una hoja con el encabezado CHARGES/CREDITS "
                "o CARGOS O CRÉDITOS."
            )
        if len(candidates) != 1:
            names = ", ".join(candidate[0].title for candidate in candidates)
            raise McaValidationError(
                "El archivo contiene varias hojas candidatas "
                f"({names}); carga un único período mensual por archivo."
            )

        (
            worksheet,
            header_row,
            amount_column,
            currency_column,
            service_column,
            transaction_column,
        ) = candidates[0]
        header_cells = next(
            worksheet.iter_rows(
                min_row=header_row,
                max_row=header_row,
            )
        )
        source_headers = _source_headers(header_cells)
        rows: list[McaSourceRow] = []
        source_rows = worksheet.iter_rows(min_row=header_row + 1)
        for row_number, cells in enumerate(source_rows, start=header_row + 1):
            if not any(cell.value is not None for cell in cells):
                continue

            amount_cell = cells[amount_column - 1]
            if amount_cell.data_type == "f":
                if all(
                    cell.value is None or cell.data_type == "f"
                    for cell in cells
                ):
                    continue
                raise McaValidationError(
                    f"{worksheet.title}!fila {row_number}: no se admiten fórmulas "
                    "en CHARGES/CREDITS; carga el valor calculado."
                )

            if currency_column is not None:
                currency = cells[currency_column - 1].value
                if currency is not None and str(currency).strip().upper() != "USD":
                    raise McaValidationError(
                        f"{worksheet.title}!fila {row_number}: la moneda de "
                        f"CHARGES/CREDITS debe ser USD, no {currency!r}."
                    )

            service_period = (
                cells[service_column - 1].value
                if service_column is not None
                else None
            )
            transaction_type = (
                cells[transaction_column - 1].value
                if transaction_column is not None
                else None
            )
            rows.append(
                McaSourceRow(
                    sheet_name=worksheet.title,
                    row_number=row_number,
                    service_period=(
                        str(service_period).strip()
                        if service_period is not None
                        else None
                    ),
                    transaction_type=(
                        str(transaction_type).strip()
                        if transaction_type is not None
                        else None
                    ),
                    amount_usd=_parse_amount(
                        amount_cell.value,
                        worksheet.title,
                        row_number,
                    ),
                    source_data={
                        header: _json_value(cell.value)
                        for header, cell in zip(source_headers, cells)
                    },
                )
            )

        if not rows:
            raise McaValidationError(
                f"La hoja {worksheet.title!r} no contiene filas con importes."
            )
        return McaWorkbook(sheet_name=worksheet.title, rows=rows)
    finally:
        workbook.close()
