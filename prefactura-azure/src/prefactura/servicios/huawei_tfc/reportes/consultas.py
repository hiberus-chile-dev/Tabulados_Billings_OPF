from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from prefactura.servicios.huawei_tfc.models import (
    HuaweiBillDetail,
    HuaweiBillingPeriod,
    HuaweiPeriodAccountSummary,
    HuaweiPeriodSummary,
)

ZERO = Decimal("0")
RECONCILIATION_TOLERANCE = Decimal("0.000000001")


def get_period_accounts(
    session: Session, period_id: int
) -> list[HuaweiPeriodAccountSummary]:
    return list(
        session.scalars(
            select(HuaweiPeriodAccountSummary)
            .where(HuaweiPeriodAccountSummary.period_id == period_id)
            .order_by(func.lower(HuaweiPeriodAccountSummary.account_name))
        )
    )


def get_period_totals(
    session: Session, period_id: int
) -> HuaweiPeriodSummary | None:
    return session.get(HuaweiPeriodSummary, period_id)


def get_annual_monthly_series(session: Session, year: int) -> list[dict]:
    periods = session.execute(
        select(HuaweiBillingPeriod, HuaweiPeriodSummary)
        .outerjoin(
            HuaweiPeriodSummary,
            HuaweiPeriodSummary.period_id == HuaweiBillingPeriod.id,
        )
        .where(HuaweiBillingPeriod.period_year == year)
        .order_by(HuaweiBillingPeriod.period_month)
    ).all()
    by_month = {
        period.period_month: (period, summary)
        for period, summary in periods
    }

    cumulative_income = ZERO
    cumulative_cost = ZERO
    result = []
    for month in range(1, 13):
        stored = by_month.get(month)
        if stored is None:
            result.append(
                {
                    "month": month,
                    "period": None,
                    "source": None,
                    "ingresos_usd": None,
                    "costos_usd": None,
                    "margen": None,
                    "cumulative_income_usd": None,
                    "cumulative_cost_usd": None,
                    "account_count": None,
                    "row_count": None,
                }
            )
            continue

        period, summary = stored
        income = Decimal(str(summary.ingresos_usd)) if summary else None
        cost = Decimal(str(summary.costos_usd)) if summary else None
        if income is not None and cost is not None:
            cumulative_income += income
            cumulative_cost += cost
        result.append(
            {
                "month": month,
                "period": period.period,
                "source": period.source,
                "ingresos_usd": income,
                "costos_usd": cost,
                "margen": Decimal(str(summary.margen)) if summary and summary.margen is not None else None,
                "cumulative_income_usd": cumulative_income if income is not None else None,
                "cumulative_cost_usd": cumulative_cost if cost is not None else None,
                "account_count": summary.account_count if summary else None,
                "row_count": period.row_count,
            }
        )
    return result


def get_annual_account_summary(session: Session, year: int) -> list[dict]:
    rows = session.execute(
        select(HuaweiPeriodAccountSummary, HuaweiBillingPeriod.period_month)
        .join(
            HuaweiBillingPeriod,
            HuaweiBillingPeriod.id == HuaweiPeriodAccountSummary.period_id,
        )
        .where(HuaweiBillingPeriod.period_year == year)
        .order_by(
            func.lower(HuaweiPeriodAccountSummary.account_name),
            HuaweiBillingPeriod.period_month,
        )
    ).all()

    accounts: dict[str, dict] = {}
    for account, month in rows:
        item = accounts.setdefault(
            account.account_name,
            {
                "account_name": account.account_name,
                "customer_id": account.customer_id,
                "ingresos_usd": ZERO,
                "costos_usd": ZERO,
                "row_count": 0,
                "months_with_data": [],
                "by_month": {},
            },
        )
        income = Decimal(str(account.ingreso_usd))
        cost = Decimal(str(account.costo_usd))
        item["ingresos_usd"] += income
        item["costos_usd"] += cost
        item["row_count"] += account.row_count or 0
        item["months_with_data"].append(month)
        item["by_month"][month] = {
            "ingresos_usd": income,
            "costos_usd": cost,
            "row_count": account.row_count,
        }
    return list(accounts.values())


def get_annual_accounts_by_month(session: Session, year: int) -> list[dict]:
    accounts = get_annual_account_summary(session, year)
    return [
        {
            "account_name": account["account_name"],
            "customer_id": account["customer_id"],
            "by_month": account["by_month"],
            "ingresos_usd": account["ingresos_usd"],
        }
        for account in accounts
    ]


def get_annual_parameters(session: Session, year: int) -> list[HuaweiBillingPeriod]:
    return list(
        session.scalars(
            select(HuaweiBillingPeriod)
            .where(HuaweiBillingPeriod.period_year == year)
            .order_by(HuaweiBillingPeriod.period_month)
        )
    )


def get_annual_details(session: Session, year: int) -> list[HuaweiBillDetail]:
    return list(
        session.scalars(
            select(HuaweiBillDetail)
            .join(
                HuaweiBillingPeriod,
                HuaweiBillingPeriod.id == HuaweiBillDetail.period_id,
            )
            .where(HuaweiBillingPeriod.period_year == year)
            .order_by(HuaweiBillingPeriod.period_month, HuaweiBillDetail.row_number)
        )
    )


def reconcile_annual_periods(session: Session, year: int) -> list[dict]:
    periods = session.execute(
        select(HuaweiBillingPeriod, HuaweiPeriodSummary)
        .outerjoin(
            HuaweiPeriodSummary,
            HuaweiPeriodSummary.period_id == HuaweiBillingPeriod.id,
        )
        .where(HuaweiBillingPeriod.period_year == year)
        .order_by(HuaweiBillingPeriod.period_month)
    ).all()
    detail_totals = {
        period_id: (int(row_count), Decimal(str(cost or 0)), Decimal(str(income or 0)))
        for period_id, row_count, cost, income in session.execute(
            select(
                HuaweiBillDetail.period_id,
                func.count(HuaweiBillDetail.id),
                func.coalesce(func.sum(HuaweiBillDetail.pretax_amount_usd), 0),
                func.coalesce(func.sum(HuaweiBillDetail.ingreso_usd), 0),
            )
            .join(
                HuaweiBillingPeriod,
                HuaweiBillingPeriod.id == HuaweiBillDetail.period_id,
            )
            .where(HuaweiBillingPeriod.period_year == year)
            .group_by(HuaweiBillDetail.period_id)
        )
    }

    results = []
    for period, summary in periods:
        count, detail_cost, detail_income = detail_totals.get(
            period.id, (0, ZERO, ZERO)
        )
        summary_cost = Decimal(str(summary.costos_usd)) if summary else ZERO
        summary_income = Decimal(str(summary.ingresos_usd)) if summary else ZERO
        cost_difference = detail_cost - summary_cost
        income_difference = detail_income - summary_income
        applicable = period.source == "DETAIL"
        reconciled = summary is not None and (
            count == (period.row_count or 0)
            and abs(cost_difference) <= RECONCILIATION_TOLERANCE
            and abs(income_difference) <= RECONCILIATION_TOLERANCE
        )
        if summary is None:
            status = "mismatch"
        elif applicable:
            status = "ok" if reconciled else "mismatch"
        else:
            status = "not_applicable"
        results.append(
            {
                "period": period.period,
                "source": period.source,
                "detail_rows": count,
                "period_rows": period.row_count,
                "detail_costs_usd": detail_cost,
                "summary_costs_usd": summary_cost,
                "cost_difference_usd": cost_difference,
                "detail_income_usd": detail_income,
                "summary_income_usd": summary_income,
                "income_difference_usd": income_difference,
                "status": status,
            }
        )
    return results
