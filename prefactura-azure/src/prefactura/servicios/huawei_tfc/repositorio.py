from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from prefactura.servicios.huawei_tfc.models import (
    HuaweiBillDetail,
    HuaweiBillingPeriod,
    HuaweiPeriodAccountSummary,
    HuaweiPeriodSummary,
)


def get_period(session: Session, period: str) -> HuaweiBillingPeriod | None:
    return session.scalar(
        select(HuaweiBillingPeriod).where(HuaweiBillingPeriod.period == period)
    )


def replace_period_data(
    session: Session,
    existing_period: HuaweiBillingPeriod | None,
    period_record: HuaweiBillingPeriod,
    details: list[HuaweiBillDetail],
    account_summaries: list[HuaweiPeriodAccountSummary],
    summary: HuaweiPeriodSummary,
) -> None:
    if existing_period is not None:
        session.execute(
            delete(HuaweiPeriodSummary).where(
                HuaweiPeriodSummary.period_id == existing_period.id
            )
        )
        session.execute(
            delete(HuaweiPeriodAccountSummary).where(
                HuaweiPeriodAccountSummary.period_id == existing_period.id
            )
        )
        session.execute(
            delete(HuaweiBillDetail).where(HuaweiBillDetail.period_id == existing_period.id)
        )
        session.delete(existing_period)
        session.flush()

    session.add(period_record)
    session.flush()
    for detail in details:
        detail.period_id = period_record.id
    for account_summary in account_summaries:
        account_summary.period_id = period_record.id
    summary.period_id = period_record.id
    session.add_all(details)
    session.add_all(account_summaries)
    session.add(summary)
    session.flush()


def reconcile_period(session: Session, period_id: int) -> tuple[Decimal, Decimal]:
    detail_rows = session.scalars(
        select(HuaweiBillDetail).where(HuaweiBillDetail.period_id == period_id)
    )
    detail_cost = sum(
        (Decimal(str(row.pretax_amount_usd)) for row in detail_rows),
        Decimal("0"),
    )
    detail_rows = session.scalars(
        select(HuaweiBillDetail).where(HuaweiBillDetail.period_id == period_id)
    )
    detail_income = sum(
        (Decimal(str(row.ingreso_usd)) for row in detail_rows),
        Decimal("0"),
    )
    summary = session.get(HuaweiPeriodSummary, period_id)
    if summary is None:
        raise RuntimeError("No se encontró el resumen persistido para reconciliar el período.")
    return detail_cost - Decimal(str(summary.costos_usd)), detail_income - Decimal(
        str(summary.ingresos_usd)
    )
