from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from prefactura.servicios.azure_pf.models import LineaPrefactura, ReglaExclusion
from prefactura.servicios.azure_pf.transformacion.reglas import gross_up


def period_totals(session: Session, period_id: int) -> tuple[Decimal, Decimal]:
    lines = session.scalars(select(LineaPrefactura).where(LineaPrefactura.periodo_id == period_id))
    quantity = sum((Decimal(str(line.quantity)) for line in lines), Decimal("0"))
    lines = session.scalars(select(LineaPrefactura).where(LineaPrefactura.periodo_id == period_id))
    total = sum((Decimal(str(line.total)) for line in lines), Decimal("0"))
    return quantity, total


def report_total(session: Session, period) -> Decimal:
    return gross_up(report_base_total(session, period), Decimal(str(period.pct_ganancia)))


def report_base_total(session: Session, period) -> Decimal:
    excluded = set(
        session.scalars(
            select(ReglaExclusion.customer_id).where(
                ReglaExclusion.periodo_id == period.id, ReglaExclusion.activa.is_(True)
            )
        )
    )
    lines = session.scalars(
        select(LineaPrefactura).where(
            LineaPrefactura.periodo_id == period.id, ~LineaPrefactura.customer_id.in_(excluded)
        )
    )
    total = sum((Decimal(str(line.total)) for line in lines), Decimal("0"))
    return total
