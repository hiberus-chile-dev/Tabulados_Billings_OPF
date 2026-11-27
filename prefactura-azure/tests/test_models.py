from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from prefactura.servicios.azure_pf.models import Cliente, LineaPrefactura, Periodo, Proyecto, ReglaExclusion


def _proyecto(s) -> Proyecto:
    p = Proyecto(codigo="azure_general", nombre="Prefactura Azure General")
    s.add(p)
    s.flush()
    return p


def _periodo(s, proyecto, anio=2026, mes=10, pct="0.0720") -> Periodo:
    per = Periodo(proyecto_id=proyecto.id, anio=anio, mes=mes, pct_ganancia=Decimal(pct))
    s.add(per)
    s.flush()
    return per


def _linea(periodo, cliente) -> LineaPrefactura:
    return LineaPrefactura(
        periodo_id=periodo.id, cliente_id=cliente.id, fila_origen=2,
        partner_id="p", customer_id=cliente.customer_id, customer_name=cliente.nombre,
        invoice_number="G1", quantity=Decimal("1"), subtotal=Decimal("3.72"),
        tax_total=Decimal("0"), total=Decimal("3.72"), currency="USD",
        charge_start_date=date(2026, 10, 1),
    )


def test_tablas_de_negocio_usan_prefijo_azure_pf():
    assert Proyecto.__tablename__ == "azure_pf_proyecto"
    assert Periodo.__tablename__ == "azure_pf_periodo"
    assert Cliente.__tablename__ == "azure_pf_cliente"
    assert LineaPrefactura.__tablename__ == "azure_pf_linea_prefactura"
    assert ReglaExclusion.__tablename__ == "azure_pf_regla_exclusion"


def test_periodo_unico_por_proyecto_anio_mes(sesion):
    proy = _proyecto(sesion)
    _periodo(sesion, proy)
    with pytest.raises(IntegrityError):
        _periodo(sesion, proy)
    sesion.rollback()  # tras un error de flush la sesión debe reiniciarse


def test_pct_ganancia_se_guarda_como_decimal_exacto(sesion):
    per = _periodo(sesion, _proyecto(sesion), pct="0.0720")
    sesion.refresh(per)
    assert per.pct_ganancia == Decimal("0.0720")


def test_pct_fuera_de_rango_es_rechazado(sesion):
    proy = _proyecto(sesion)
    with pytest.raises(IntegrityError):
        _periodo(sesion, proy, pct="1.5")
    sesion.rollback()


def test_cada_periodo_conserva_su_propio_pct(sesion):
    proy = _proyecto(sesion)
    a = _periodo(sesion, proy, mes=9, pct="0.0720")
    b = _periodo(sesion, proy, mes=10, pct="0.0800")
    assert (a.pct_ganancia, b.pct_ganancia) == (Decimal("0.0720"), Decimal("0.0800"))


def test_borrar_periodo_borra_sus_lineas(sesion):
    proy = _proyecto(sesion)
    cli = Cliente(proyecto_id=proy.id, customer_id="c-1", nombre="Cliente 1")
    sesion.add(cli)
    sesion.flush()
    per = _periodo(sesion, proy)
    sesion.add(_linea(per, cli))
    sesion.flush()
    assert sesion.scalar(select(func.count()).select_from(LineaPrefactura)) == 1

    sesion.delete(per)
    sesion.flush()
    assert sesion.scalar(select(func.count()).select_from(LineaPrefactura)) == 0
