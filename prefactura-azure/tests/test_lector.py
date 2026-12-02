from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from prefactura.servicios.azure_pf.ingesta.esquema import EXPECTED_HEADERS
from prefactura.servicios.azure_pf.ingesta.lector import (
    ValidationError,
    read_excel,
    read_source,
)


def _valid_source_frame():
    values = {column: [1] for column in EXPECTED_HEADERS}
    values["CustomerId"] = ["customer-1"]
    values["CustomerName"] = ["Cliente de prueba"]
    values["Subtotal"] = [10.0]
    values["TaxTotal"] = [0.0]
    values["Total"] = [10.0]
    return pd.DataFrame(values)


def test_lee_hoja_de_origen_con_nombre_no_estandar(tmp_path):
    source = tmp_path / "source.xlsx"
    with pd.ExcelWriter(source) as writer:
        _valid_source_frame().to_excel(writer, sheet_name="Datos Azure", index=False)

    result = read_excel(source)

    assert len(result) == 1
    assert result.loc[0, "CustomerId"] == "customer-1"


def test_prioriza_datasource_si_existen_otras_hojas(tmp_path):
    source = tmp_path / "with_report.xlsx"
    with pd.ExcelWriter(source) as writer:
        pd.DataFrame({"Descripcion": ["Reporte"]}).to_excel(writer, sheet_name="Reporte", index=False)
        _valid_source_frame().to_excel(writer, sheet_name="DataSource", index=False)

    result = read_excel(source)

    assert result.loc[0, "CustomerId"] == "customer-1"


def test_informa_si_el_excel_no_contiene_hoja_de_origen(tmp_path):
    source = tmp_path / "output.xlsx"
    with pd.ExcelWriter(source) as writer:
        pd.DataFrame({"Mes": ["2026-11"], "Total": [10]}).to_excel(
            writer, sheet_name="Reporte", index=False
        )

    with pytest.raises(ValidationError, match="archivo de origen"):
        read_excel(source)


def _csv_frame():
    return pd.DataFrame(
        [
            {
                "CustomerId": "customer-1",
                "CustomerName": "  Cliente   Azure ",
                "OrderDate": "30-11-2026",
                "ProductId": "DZH100",
                "UnitPrice": "3",
                "Quantity": "2.5",
                "Subtotal": "7.5",
                "TaxTotal": "1",
                "Total": "8.5",
                "ChargeStartDate": "2026-11-01T00:00:00.000Z",
                "ChargeEndDate": "30-11-2026",
            },
            {
                "CustomerId": "",
                "CustomerName": "",
                "ProductId": "CFQ100",
                "Total": "",
            },
        ],
        columns=EXPECTED_HEADERS,
    )


def test_lee_csv_filtra_productid_dzh_y_parsea_numeros_y_fechas(tmp_path):
    source = tmp_path / "source.csv"
    _csv_frame().to_csv(source, index=False)

    frame = read_source(source)

    assert len(frame) == 1
    row = frame.iloc[0]
    assert row["CustomerName"] == "Cliente Azure"
    assert row["UnitPrice"] == Decimal("3")
    assert row["Quantity"] == Decimal("2.5")
    assert row["Subtotal"] == Decimal("7.5")
    assert row["TaxTotal"] == Decimal("1")
    assert row["Total"] == Decimal("8.5")
    assert row["OrderDate"] == date(2026, 11, 30)
    assert row["ChargeStartDate"] == date(2026, 11, 1)
    assert row["ChargeEndDate"] == date(2026, 11, 30)


def test_lee_csv_con_alias_change_start_end_date(tmp_path):
    source = tmp_path / "aliases.csv"
    frame = _csv_frame().iloc[:1].rename(
        columns={
            "ChargeStartDate": "ChangeStartDate",
            "ChargeEndDate": "ChangeEndDate",
        }
    )
    frame.to_csv(source, index=False)

    result = read_source(source)

    assert result.loc[0, "ChargeStartDate"] == date(2026, 11, 1)
    assert result.loc[0, "ChargeEndDate"] == date(2026, 11, 30)


def test_csv_rechaza_decimal_invalido_y_fecha_invalida(tmp_path):
    source = tmp_path / "invalid.csv"
    frame = _csv_frame().iloc[:1].copy()
    frame.loc[0, "UnitPrice"] = "not-a-number"
    frame.to_csv(source, index=False)
    with pytest.raises(ValidationError, match="UnitPrice no es numérico"):
        read_source(source)

    frame.loc[0, "UnitPrice"] = "3"
    frame.loc[0, "OrderDate"] = "2026/11/30"
    frame.to_csv(source, index=False)
    with pytest.raises(ValidationError, match="OrderDate debe tener formato"):
        read_source(source)


def test_lector_csv_preserva_numero_de_fila_original(tmp_path):
    source = tmp_path / "row_numbers.csv"
    frame = _csv_frame()
    frame.loc[0, "ProductId"] = "NOT-AZURE"
    frame.loc[1, "ProductId"] = "DZH200"
    frame.loc[1, "CustomerId"] = "customer-2"
    frame.loc[1, "CustomerName"] = "Cliente incluido"
    frame.loc[1, "Total"] = "1"
    frame.to_csv(source, index=False)

    result = read_source(source)

    assert result.index.tolist() == [1]
