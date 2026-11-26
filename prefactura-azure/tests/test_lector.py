import pandas as pd
import pytest

from prefactura.servicios.azure_pf.ingesta.esquema import EXPECTED_HEADERS
from prefactura.servicios.azure_pf.ingesta.lector import ValidationError, read_excel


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
