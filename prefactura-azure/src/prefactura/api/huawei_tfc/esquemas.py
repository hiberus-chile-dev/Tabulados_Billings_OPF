from decimal import Decimal

from pydantic import BaseModel


class HuaweiProcessParameters(BaseModel):
    default_margin_pct: Decimal
    margin_overrides: dict[str, Decimal]


class HuaweiProcessResponse(BaseModel):
    period: str
    replaced: bool
    rows_loaded: int
    accounts: int
    ingresos_usd: Decimal
    costos_usd: Decimal
    margen: Decimal | None
    warnings: list[str]
    parameters: HuaweiProcessParameters


class HuaweiAccountSummary(BaseModel):
    account_name: str
    customer_id: str | None
    ingresos_usd: Decimal
    costos_usd: Decimal
    margen: Decimal | None
    row_count: int | None
    margin_pct_applied: Decimal | None


class HuaweiPeriodTotals(BaseModel):
    ingresos_usd: Decimal
    costos_usd: Decimal
    margen: Decimal | None
    account_count: int | None


class HuaweiReconciliation(BaseModel):
    period: str
    source: str
    detail_rows: int
    period_rows: int | None
    detail_costs_usd: Decimal
    summary_costs_usd: Decimal
    cost_difference_usd: Decimal
    detail_income_usd: Decimal
    summary_income_usd: Decimal
    income_difference_usd: Decimal
    status: str


class HuaweiPeriodReport(BaseModel):
    period: str
    source: str
    totals: HuaweiPeriodTotals
    accounts: list[HuaweiAccountSummary]
    reconciliation: HuaweiReconciliation
