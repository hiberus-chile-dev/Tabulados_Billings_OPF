"""El mapeo de columnas del Excel debe coincidir con el modelo."""
from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Date, Numeric, String, Text, inspect, select

from prefactura.servicios.azure_pf.models import LineaPrefactura
from prefactura.servicios.azure_pf.ingesta.esquema import (
    COLUMNAS_ORIGEN,
    DATE_FIELDS,
    DECIMAL_FIELDS,
    EXPECTED_HEADERS,
    INTEGER_FIELDS,
    STRING_LENGTHS,
    TEXT_FIELDS,
)
from prefactura.servicios.azure_pf.carga import load_period


def test_son_47_columnas_de_la_A_a_la_AU():
    assert len(COLUMNAS_ORIGEN) == 47
    assert COLUMNAS_ORIGEN[0][0] == "A" and COLUMNAS_ORIGEN[-1][0] == "AU"


def test_cada_columna_origen_existe_en_el_modelo():
    atributos = {c.key for c in inspect(LineaPrefactura).mapper.column_attrs}
    faltan = [a for _, _, a in COLUMNAS_ORIGEN if a not in atributos]
    assert faltan == []


def test_tipos_sql_evitan_varchar_genericos_para_campos_tipados():
    columnas = {column.key: column.type for column in inspect(LineaPrefactura).mapper.columns}
    source_attributes = {attribute for _, _, attribute in COLUMNAS_ORIGEN}
    typed_attributes = (
        DATE_FIELDS
        | DECIMAL_FIELDS
        | INTEGER_FIELDS
        | TEXT_FIELDS
        | (set(STRING_LENGTHS) - {"customer_id", "customer_name"})
    )
    assert source_attributes - {"customer_id", "customer_name"} == typed_attributes
    assert isinstance(columnas["mpn_id"], BigInteger)
    assert isinstance(columnas["order_date"], Date)
    assert isinstance(columnas["unit_price"], Numeric)
    assert isinstance(columnas["total"], Numeric)
    assert columnas["customer_name"].length == 250
    assert columnas["partner_id"].length == 100
    assert columnas["customer_domain_name"].length == 150
    assert isinstance(columnas["billing_frequency"], String)
    assert columnas["billing_frequency"].length == 20
    assert isinstance(columnas["charge_type"], String)
    assert columnas["charge_type"].length >= 15
    assert isinstance(columnas["reference_id"], Text)
    assert isinstance(columnas["product_qualifiers"], Text)


def test_carga_persiste_valores_con_tipos_nativos(sesion, azure_excel_source):
    period = load_period(sesion, azure_excel_source, 2026, 11, Decimal("0.0720"))
    line = sesion.scalar(
        select(LineaPrefactura).where(
            LineaPrefactura.periodo_id == period.id,
            LineaPrefactura.order_date.is_not(None),
            LineaPrefactura.unit_price.is_not(None),
            LineaPrefactura.mpn_id.is_not(None),
        )
    )
    assert isinstance(line.order_date, date)
    assert isinstance(line.unit_price, Decimal)
    assert isinstance(line.mpn_id, int)


def test_carga_csv_persiste_solo_productid_dzh_y_fechas_nativas(sesion, tmp_path):
    import pandas as pd

    values = {column: ["", ""] for column in EXPECTED_HEADERS}
    values.update(
        CustomerId=["customer-1", ""],
        CustomerName=["Cliente CSV", ""],
        ProductId=["DZH100", "OTHER100"],
        OrderDate=["30-11-2026", ""],
        UnitPrice=["3", ""],
        Quantity=["2.5", ""],
        Subtotal=["7.5", ""],
        TaxTotal=["1", ""],
        Total=["8.5", ""],
        ChargeStartDate=["2026-11-01T00:00:00.000Z", ""],
        ChargeEndDate=["30-11-2026", ""],
    )
    source = tmp_path / "source.csv"
    pd.DataFrame(values).to_csv(source, index=False)

    period = load_period(sesion, source, 2026, 11, Decimal("0.0720"))
    line = sesion.scalar(
        select(LineaPrefactura).where(LineaPrefactura.periodo_id == period.id)
    )
    assert line is not None
    assert line.product_id == "DZH100"
    assert line.order_date == date(2026, 11, 30)
    assert line.charge_start_date == date(2026, 11, 1)
    assert line.charge_end_date == date(2026, 11, 30)
    assert line.unit_price == Decimal("3")
    assert line.quantity == Decimal("2.5")
    assert line.subtotal == Decimal("7.5")
    assert line.tax_total == Decimal("1")
    assert line.total == Decimal("8.5")
    assert sesion.scalar(
        select(LineaPrefactura.id).where(
            LineaPrefactura.periodo_id == period.id,
            LineaPrefactura.product_id == "OTHER100",
        )
    ) is None
