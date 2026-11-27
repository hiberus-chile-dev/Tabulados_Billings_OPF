from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from prefactura.servicios.huawei_tfc.calculo import (
    RECONCILIATION_TOLERANCE,
    calculate_workbook,
)
from prefactura.servicios.huawei_tfc.ingesta.lector import (
    HuaweiValidationError,
    read_huawei_workbook,
)
from prefactura.servicios.huawei_tfc.models import (
    HuaweiBillDetail,
    HuaweiBillingPeriod,
    HuaweiPeriodAccountSummary,
    HuaweiPeriodSummary,
)
from prefactura.servicios.huawei_tfc.parametros import (
    default_margin_settings,
    parse_margin,
    parse_margin_overrides,
)
from prefactura.servicios.huawei_tfc.repositorio import (
    get_period,
    reconcile_period,
    replace_period_data,
)


def process_huawei_file(
    session: Session,
    file: BinaryIO,
    filename: str,
    year: int,
    month: int,
    default_margin_pct: str | None = None,
    margin_overrides: str | None = None,
) -> dict:
    if Path(filename).suffix.lower() != ".xlsx":
        raise HuaweiValidationError("El archivo debe tener extensión .xlsx.")
    if not 1 <= month <= 12:
        raise HuaweiValidationError("month debe estar entre 1 y 12.")
    if not 1 <= year <= 9999:
        raise HuaweiValidationError("year debe ser un año válido.")

    file_hash = _sha256_file(file)
    workbook_data = read_huawei_workbook(file)
    requested_period = f"{year:04d}-{month:02d}"
    if workbook_data.billing_cycle != requested_period:
        raise HuaweiValidationError(
            f"El período solicitado {requested_period} no coincide con Billing Cycle "
            f"{workbook_data.billing_cycle} del archivo."
        )

    configured_default, configured_overrides = (
        default_margin_settings()
        if default_margin_pct is None or margin_overrides is None
        else (None, None)
    )
    margin = (
        parse_margin(default_margin_pct, "default_margin_pct")
        if default_margin_pct is not None
        else configured_default
    )
    overrides = (
        parse_margin_overrides(margin_overrides)
        if margin_overrides is not None
        else configured_overrides
    )
    calculation = calculate_workbook(
        workbook_data.rows,
        workbook_data.headers,
        margin,
        overrides,
    )
    account_names = set(calculation.account_totals)
    warnings = [
        f"El override para '{account}' no se aplicó porque la cuenta no aparece en el archivo."
        for account in overrides
        if account not in account_names
    ]

    existing_period = get_period(session, requested_period)
    replaced = existing_period is not None
    period_record = HuaweiBillingPeriod(
        period=requested_period,
        period_date=date(year, month, 1),
        period_year=year,
        period_month=month,
        source="DETAIL",
        default_margin_pct=margin,
        margin_overrides={account: str(value) for account, value in overrides.items()},
        source_filename=Path(filename).name[:255],
        file_sha256=file_hash,
        row_count=len(calculation.details),
    )
    detail_models = [
        HuaweiBillDetail(row_number=detail.row_number, **detail.values)
        for detail in calculation.details
    ]
    account_models = [
        HuaweiPeriodAccountSummary(
            account_name=account_name,
            customer_id=account.customer_id,
            ingreso_usd=account.ingreso_usd,
            costo_usd=account.costo_usd,
            margin_pct_applied=account.margin_pct_applied,
            row_count=account.row_count,
        )
        for account_name, account in calculation.account_totals.items()
    ]
    summary_model = HuaweiPeriodSummary(
        ingresos_usd=calculation.ingresos_usd,
        costos_usd=calculation.costos_usd,
        margen=calculation.margen,
        account_count=len(calculation.account_totals),
    )
    replace_period_data(
        session,
        existing_period,
        period_record,
        detail_models,
        account_models,
        summary_model,
    )
    cost_difference, income_difference = reconcile_period(session, period_record.id)
    if (
        abs(cost_difference) > RECONCILIATION_TOLERANCE
        or abs(income_difference) > RECONCILIATION_TOLERANCE
    ):
        raise RuntimeError(
            "La reconciliación entre el detalle y el resumen del período no fue satisfactoria."
        )

    return {
        "period": requested_period,
        "replaced": replaced,
        "rows_loaded": len(calculation.details),
        "accounts": len(calculation.account_totals),
        "ingresos_usd": calculation.ingresos_usd,
        "costos_usd": calculation.costos_usd,
        "margen": calculation.margen,
        "warnings": warnings,
        "parameters": {
            "default_margin_pct": margin,
            "margin_overrides": overrides,
        },
        "validation_totals": {
            "customer_expenditure_usd": calculation.expenditure_usd,
            "coupons_used_usd": calculation.coupons_usd,
            "amount_after_coupons_usd": calculation.amount_after_coupons_usd,
            "tax_amount_usd": calculation.tax_usd,
            "amount_due_usd": calculation.amount_due_usd,
        },
    }


def _sha256_file(file: BinaryIO) -> str:
    position = file.tell()
    file.seek(0)
    digest = sha256()
    for chunk in iter(lambda: file.read(1024 * 1024), b""):
        digest.update(chunk)
    file.seek(position)
    return digest.hexdigest()
