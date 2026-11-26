from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
import pytest

from prefactura.servicios.azure_pf.carga import load_period
from prefactura.servicios.azure_pf.reportes.excel import export_period


def test_exporta_todos_los_periodos_del_anio_en_un_libro(sesion, tmp_path):
    source = Path(__file__).parents[1] / "dataExample" / "inputAzure.xlsx"
    september = load_period(sesion, source, 2026, 9, Decimal("0.0720"))
    load_period(sesion, source, 2026, 10, Decimal("0.0720"))
    output = tmp_path / "reporte_2026.xlsx"

    export_period(sesion, september, output)

    workbook = load_workbook(output, data_only=True)
    assert workbook.sheetnames == [
        "septiembre",
        "septiembre_detalle",
        "octubre",
        "octubre_detalle",
        "Reporte",
    ]
    report = workbook["Reporte"]
    assert report["A2"].value == "Septiembre 2026"
    assert report["A3"].value == "Octubre 2026"
    assert report["A4"].value == "TOTAL"
    assert report["C4"].value == report["C2"].value + report["C3"].value
    assert report["E4"].value == pytest.approx(report["E2"].value + report["E3"].value)
    assert workbook["septiembre"]["A22"].value == "TOTAL"
    detail = workbook["septiembre_detalle"]
    assert detail["A1"].value == "PartnerId"
    assert detail["B1"].value == "CustomerId"
    assert detail.max_row == 865
    assert detail["R2"].value == 1
