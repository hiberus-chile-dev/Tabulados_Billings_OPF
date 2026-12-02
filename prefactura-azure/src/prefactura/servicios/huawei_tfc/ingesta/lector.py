from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any, BinaryIO
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


REQUIRED_COLUMNS = {
    "Billing Cycle",
    "Customer ID",
    "Account Name",
    "Partner Account Name",
    "Product Type",
    "Product Name",
    "Product ID",
    "Billing Item",
    "Customer Expenditure(USD)",
    "Coupons Used(USD)",
    "Amount after Coupons(USD)",
    "Settlement Type",
    "Settlement Discount",
    "Pre-tax Amount(USD)",
    "Tax Amount(USD)",
    "Amount Due(USD)",
    "Start Time",
    "End Time",
}

MAPPED_COLUMNS = {
    "Customer ID",
    "Account Name",
    "Partner Account Name",
    "Product Type",
    "Product Name",
    "Product ID",
    "Billing Item",
    "Region",
    "Unit Price",
    "Usage",
    "Usage Unit",
    "Customer Expenditure(USD)",
    "Coupons Used(USD)",
    "Amount after Coupons(USD)",
    "Settlement Type",
    "Settlement Discount",
    "Pre-tax Amount(USD)",
    "Tax Amount(USD)",
    "Amount Due(USD)",
    "Start Time",
    "End Time",
}

MANUAL_COLUMNS = {"Hiberus sin forumla", "hiberus"}
PERIOD_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class HuaweiValidationError(ValueError):
    """Error de formato o contenido que debe responderse como HTTP 422."""


@dataclass(frozen=True)
class HuaweiInputRow:
    row_number: int
    values: dict[str, Any]


@dataclass(frozen=True)
class HuaweiWorkbook:
    billing_cycle: str
    headers: tuple[str, ...]
    rows: tuple[HuaweiInputRow, ...]


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def read_huawei_workbook(source: BinaryIO) -> HuaweiWorkbook:
    try:
        workbook = load_workbook(source, read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise HuaweiValidationError("El archivo no es un libro Excel .xlsx válido.") from exc

    try:
        candidates = []
        for worksheet in workbook.worksheets:
            rows = worksheet.iter_rows(values_only=True)
            raw_headers = next(rows, None)
            if raw_headers is None:
                continue
            headers = tuple(
                str(value).strip() if value is not None else ""
                for value in raw_headers
            )
            if REQUIRED_COLUMNS.issubset(headers):
                candidates.append((worksheet.title, headers, rows))

        if not candidates:
            raise HuaweiValidationError(
                "No se encontró una hoja con los encabezados requeridos de Huawei. "
                f"Hojas disponibles: {', '.join(workbook.sheetnames)}."
            )
        if len(candidates) > 1:
            names = ", ".join(candidate[0] for candidate in candidates)
            raise HuaweiValidationError(
                "Se encontraron varias hojas con los encabezados de datos Huawei: "
                f"{names}. Deja una sola hoja de origen."
            )

        sheet_name, headers, rows = candidates[0]
        non_empty_headers = [header for header in headers if header]
        duplicates = sorted(
            header for header in set(non_empty_headers)
            if non_empty_headers.count(header) > 1
        )
        if duplicates:
            raise HuaweiValidationError(
                f"Hay encabezados duplicados después de normalizar espacios: {', '.join(duplicates)}."
            )
        missing = sorted(REQUIRED_COLUMNS - set(headers))
        if missing:
            raise HuaweiValidationError(
                f"Faltan columnas requeridas en '{sheet_name}': {', '.join(missing)}."
            )

        input_rows: list[HuaweiInputRow] = []
        cycles: set[str] = set()
        positions = {header: index for index, header in enumerate(headers) if header}
        for row_number, raw_row in enumerate(rows, start=2):
            if not any(value is not None for value in raw_row):
                continue
            values = {
                header: raw_row[index] if index < len(raw_row) else None
                for header, index in positions.items()
            }
            cycle_value = values.get("Billing Cycle")
            cycle = str(cycle_value).strip() if cycle_value is not None else ""
            if not PERIOD_PATTERN.fullmatch(cycle):
                raise HuaweiValidationError(
                    f"Fila {row_number}: Billing Cycle debe tener formato YYYY-MM."
                )
            cycles.add(cycle)
            input_rows.append(HuaweiInputRow(row_number=row_number, values=values))

        if not input_rows:
            raise HuaweiValidationError(
                f"La hoja '{sheet_name}' no contiene filas de datos."
            )
        if len(cycles) != 1:
            raise HuaweiValidationError(
                "Billing Cycle debe ser único en todo el archivo; se encontraron: "
                + ", ".join(sorted(cycles))
                + "."
            )
        return HuaweiWorkbook(
            billing_cycle=next(iter(cycles)),
            headers=headers,
            rows=tuple(input_rows),
        )
    finally:
        workbook.close()


def parse_decimal(value: Any, row_number: int, column: str, *, required: bool) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise HuaweiValidationError(
                f"Fila {row_number}: la columna '{column}' no puede estar vacía."
            )
        return None
    try:
        parsed = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, ValueError) as exc:
        raise HuaweiValidationError(
            f"Fila {row_number}: '{column}' debe ser numérico."
        ) from exc
    if not parsed.is_finite():
        raise HuaweiValidationError(
            f"Fila {row_number}: '{column}' debe ser un número finito."
        )
    return parsed


def parse_settlement_discount(value: Any, row_number: int) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    text = str(value).strip()
    has_percent = text.endswith("%")
    parsed = parse_decimal(text[:-1] if has_percent else text, row_number, "Settlement Discount", required=True)
    if parsed is None:
        raise HuaweiValidationError(
            f"Fila {row_number}: 'Settlement Discount' debe ser numérico."
        )
    return parsed / Decimal("100") if has_percent else parsed


def to_extra_json(headers: tuple[str, ...], values: dict[str, Any]) -> dict[str, Any]:
    return {
        header: _json_value(values.get(header))
        for header in headers
        if header and header not in MAPPED_COLUMNS and header not in MANUAL_COLUMNS
    }
