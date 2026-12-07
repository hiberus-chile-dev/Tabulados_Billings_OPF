import pytest
from sqlalchemy import Float, JSON, func, select
from sqlalchemy.exc import IntegrityError

from prefactura.servicios.azure_mca.models import McaDetalle, McaPeriodo


def _periodo(session, year=2026, month=10, pct=0.03):
    periodo = McaPeriodo(anio=year, mes=month, pct_cargo=pct)
    session.add(periodo)
    session.flush()
    return periodo


def test_mca_tables_use_separate_prefix_and_float_columns():
    assert McaPeriodo.__tablename__ == "azure_mca_periodo"
    assert McaDetalle.__tablename__ == "azure_mca_detalle"
    assert isinstance(McaPeriodo.__table__.c.pct_cargo.type, Float)
    assert isinstance(McaDetalle.__table__.c.cargos_creditos_usd.type, Float)
    assert isinstance(McaDetalle.__table__.c.datos_origen.type, JSON)


def test_mca_period_is_unique_by_year_and_month(sesion):
    _periodo(sesion)
    with pytest.raises(IntegrityError):
        _periodo(sesion)
    sesion.rollback()


def test_mca_period_validates_month_and_charge_percentage(sesion):
    with pytest.raises(IntegrityError):
        _periodo(sesion, month=13)
    sesion.rollback()

    with pytest.raises(IntegrityError):
        _periodo(sesion, pct=1.0)
    sesion.rollback()


def test_mca_details_are_cascade_deleted_with_period(sesion):
    periodo = _periodo(sesion)
    sesion.add(
        McaDetalle(
            periodo_id=periodo.id,
            hoja_origen="Octubre2026",
            fila_origen=2,
            periodo_servicio="10/1/2026 - 10/31/2026",
            tipo_transaccion="Usage charges",
            moneda="USD",
            cargos_creditos_usd=1234.56,
        )
    )
    sesion.flush()

    sesion.delete(periodo)
    sesion.flush()
    assert sesion.scalar(select(func.count()).select_from(McaDetalle)) == 0


def test_mca_detail_rejects_non_usd_currency(sesion):
    periodo = _periodo(sesion)
    sesion.add(
        McaDetalle(
            periodo_id=periodo.id,
            hoja_origen="source",
            fila_origen=2,
            moneda="CLP",
            cargos_creditos_usd=10.0,
        )
    )
    with pytest.raises(IntegrityError):
        sesion.flush()
    sesion.rollback()
