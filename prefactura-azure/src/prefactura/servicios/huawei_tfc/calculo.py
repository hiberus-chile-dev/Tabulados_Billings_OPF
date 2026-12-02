from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Any

from prefactura.servicios.huawei_tfc.ingesta.lector import (
    HuaweiInputRow,
    HuaweiValidationError,
    parse_decimal,
    parse_settlement_discount,
    to_extra_json,
)

ZERO = Decimal("0")
RECONCILIATION_TOLERANCE = Decimal("0.000000001")


@dataclass(frozen=True)
class CalculatedDetail:
    row_number: int
    values: dict[str, Any]


@dataclass(frozen=True)
class AccountTotals:
    customer_id: str
    ingreso_usd: Decimal
    costo_usd: Decimal
    margin_pct_applied: Decimal
    row_count: int


@dataclass(frozen=True)
class HuaweiCalculation:
    details: tuple[CalculatedDetail, ...]
    account_totals: dict[str, AccountTotals]
    ingresos_usd: Decimal
    costos_usd: Decimal
    margen: Decimal | None
    expenditure_usd: Decimal
    coupons_usd: Decimal
    amount_after_coupons_usd: Decimal
    tax_usd: Decimal
    amount_due_usd: Decimal


def calculate_workbook(
    rows: tuple[HuaweiInputRow, ...],
    headers: tuple[str, ...],
    default_margin_pct: Decimal,
    margin_overrides: dict[str, Decimal],
) -> HuaweiCalculation:
    account_customer_ids: dict[str, str] = {}
    account_totals: dict[str, list[Any]] = {}
    details: list[CalculatedDetail] = []
    costs = ZERO
    incomes = ZERO
    expenditure_total = ZERO
    coupons_total = ZERO
    after_coupons_total = ZERO
    tax_total = ZERO
    amount_due_total = ZERO

    with localcontext() as decimal_context:
        decimal_context.prec = 40
        for item in rows:
            values = item.values
            account_name = values.get("Account Name")
            customer_id = values.get("Customer ID")
            if not isinstance(account_name, str) or not account_name:
                raise HuaweiValidationError(
                    f"Fila {item.row_number}: 'Account Name' no puede estar vacío."
                )
            if customer_id is None or not str(customer_id).strip():
                raise HuaweiValidationError(
                    f"Fila {item.row_number}: 'Customer ID' no puede estar vacío."
                )
            customer_id = str(customer_id).strip()
            previous_customer_id = account_customer_ids.setdefault(account_name, customer_id)
            if previous_customer_id != customer_id:
                raise HuaweiValidationError(
                    f"Fila {item.row_number}: la cuenta '{account_name}' tiene más de un Customer ID."
                )

            margin = margin_overrides.get(account_name, default_margin_pct)
            expenditure = _required_decimal(
                values.get("Customer Expenditure(USD)"),
                item.row_number,
                "Customer Expenditure(USD)",
            )
            coupons = _required_decimal(
                values.get("Coupons Used(USD)"),
                item.row_number,
                "Coupons Used(USD)",
            )
            after_coupons = _required_decimal(
                values.get("Amount after Coupons(USD)"),
                item.row_number,
                "Amount after Coupons(USD)",
            )
            cost = _required_decimal(
                values.get("Pre-tax Amount(USD)"),
                item.row_number,
                "Pre-tax Amount(USD)",
            )
            tax = _required_decimal(
                values.get("Tax Amount(USD)"),
                item.row_number,
                "Tax Amount(USD)",
            )
            amount_due = _required_decimal(
                values.get("Amount Due(USD)"),
                item.row_number,
                "Amount Due(USD)",
            )
            if abs(after_coupons - (expenditure - coupons)) > RECONCILIATION_TOLERANCE:
                raise HuaweiValidationError(
                    f"Fila {item.row_number}: Amount after Coupons(USD) no coincide "
                    "con Customer Expenditure(USD) - Coupons Used(USD)."
                )
            if abs(amount_due - (cost + tax)) > RECONCILIATION_TOLERANCE:
                raise HuaweiValidationError(
                    f"Fila {item.row_number}: Amount Due(USD) no coincide "
                    "con Pre-tax Amount(USD) + Tax Amount(USD)."
                )

            unit_price = parse_decimal(
                values.get("Unit Price"), item.row_number, "Unit Price", required=False
            )
            usage = parse_decimal(
                values.get("Usage"), item.row_number, "Usage", required=False
            )
            total_usage = parse_decimal(
                values.get("Total Usage (Pricing Unit)"),
                item.row_number,
                "Total Usage (Pricing Unit)",
                required=False,
            )
            discount = parse_settlement_discount(
                values.get("Settlement Discount"), item.row_number
            )
            income = cost / (Decimal("1") - margin)
            extra_values = dict(values)
            if "Total Usage (Pricing Unit)" in headers:
                extra_values["Total Usage (Pricing Unit)"] = total_usage

            account = account_totals.setdefault(
                account_name,
                [customer_id, ZERO, ZERO, margin, 0],
            )
            account[1] += income
            account[2] += cost
            account[4] += 1
            incomes += income
            costs += cost
            expenditure_total += expenditure
            coupons_total += coupons
            after_coupons_total += after_coupons
            tax_total += tax
            amount_due_total += amount_due

            details.append(
                CalculatedDetail(
                    row_number=item.row_number,
                    values={
                        "customer_id": customer_id,
                        "account_name": account_name,
                        "partner_account_name": _optional_text(values.get("Partner Account Name")),
                        "product_type": _optional_text(values.get("Product Type")),
                        "product_name": _optional_text(values.get("Product Name")),
                        "product_id": _optional_text(values.get("Product ID")),
                        "billing_item": _optional_text(values.get("Billing Item")),
                        "region": _optional_text(values.get("Region")),
                        "unit_price": unit_price,
                        "usage_amount": usage,
                        "usage_unit": _optional_text(values.get("Usage Unit")),
                        "customer_expenditure_usd": expenditure,
                        "coupons_used_usd": coupons,
                        "amount_after_coupons_usd": after_coupons,
                        "settlement_type": _optional_text(values.get("Settlement Type")),
                        "settlement_discount_pct": discount,
                        "pretax_amount_usd": cost,
                        "tax_amount_usd": tax,
                        "amount_due_usd": amount_due,
                        "margin_pct_applied": margin,
                        "ingreso_usd": income,
                        "start_time_raw": _format_date(
                            values.get("Start Time"), item.row_number, "Start Time"
                        ),
                        "end_time_raw": _format_date(
                            values.get("End Time"), item.row_number, "End Time"
                        ),
                        "extra_json": to_extra_json(headers, extra_values),
                    },
                )
            )

    finalized_accounts = {
        account_name: AccountTotals(
            customer_id=values[0],
            ingreso_usd=values[1],
            costo_usd=values[2],
            margin_pct_applied=values[3],
            row_count=values[4],
        )
        for account_name, values in account_totals.items()
    }
    margin_total = (incomes - costs) / incomes if incomes else None
    return HuaweiCalculation(
        details=tuple(details),
        account_totals=finalized_accounts,
        ingresos_usd=incomes,
        costos_usd=costs,
        margen=margin_total,
        expenditure_usd=expenditure_total,
        coupons_usd=coupons_total,
        amount_after_coupons_usd=after_coupons_total,
        tax_usd=tax_total,
        amount_due_usd=amount_due_total,
    )


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def _format_date(value: Any, row_number: int, column: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    else:
        text = str(value).strip()
        try:
            if "/" in text[:10]:
                parsed = datetime.strptime(text[:10], "%m/%d/%Y").date()
            elif len(text) >= 10 and text[2:3] == "-" and text[5:6] == "-":
                parsed = datetime.strptime(text[:10], "%d-%m-%Y").date()
            else:
                parsed = datetime.fromisoformat(
                    text.replace("Z", "+00:00").split(" GMT", 1)[0]
                ).date()
        except ValueError as exc:
            raise HuaweiValidationError(
                f"Fila {row_number}: '{column}' debe ser una fecha válida "
                "y se exportará como dd-mm-yyyy."
            ) from exc
    return parsed.strftime("%d-%m-%Y")


def _required_decimal(value: Any, row_number: int, column: str) -> Decimal:
    parsed = parse_decimal(value, row_number, column, required=True)
    if parsed is None:
        raise HuaweiValidationError(
            f"Fila {row_number}: la columna '{column}' no puede estar vacía."
        )
    return parsed
