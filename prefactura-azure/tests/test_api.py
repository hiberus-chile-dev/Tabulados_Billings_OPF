import asyncio

import pytest
from fastapi import HTTPException

from prefactura.api.main import app
from prefactura.api.azure_mca import router as azure_mca_router
from prefactura.api.azure_pf import router as azure_pf_router
from prefactura.servicios.azure_pf.reportes.descarga import NoReportDataError
from prefactura.servicios.azure_mca.reportes.excel import NoMcaReportDataError


def test_api_expone_endpointo_de_procesamiento():
    schema = app.openapi()
    assert "/api/v1/process" in schema["paths"]
    assert "post" in schema["paths"]["/api/v1/process"]


def test_api_expone_endpointo_de_prefactura_azure_mca():
    schema = app.openapi()
    assert "/api/v1/mca/process" in schema["paths"]
    assert "post" in schema["paths"]["/api/v1/mca/process"]


def test_api_expone_descarga_del_reporte_anual():
    schema = app.openapi()
    assert "/api/v1/report" in schema["paths"]
    operation = schema["paths"]["/api/v1/report"]["get"]
    parameters = operation["parameters"]
    assert any(parameter["name"] == "year" and parameter["in"] == "query" for parameter in parameters)
    binary_schema = operation["responses"]["200"]["content"][
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ]["schema"]
    assert binary_schema == {"type": "string", "format": "binary"}


def test_descarga_reporte_anual_devuelve_archivo_xlsx(monkeypatch, tmp_path):
    report_path = tmp_path / "prefactura_azure_2026.xlsx"
    report_path.write_bytes(b"test-xlsx")
    monkeypatch.setattr(
        azure_pf_router,
        "generate_annual_report",
        lambda year: report_path,
    )

    response = azure_pf_router.download_annual_report(2026)
    assert response.media_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "prefactura_azure_2026.xlsx" in response.headers["content-disposition"]
    asyncio.run(response.background())
    assert not report_path.exists()


def test_descarga_reporte_anual_sin_datos_responde_404(monkeypatch):
    def no_data(year):
        raise NoReportDataError(f"No hay períodos cargados para el año {year}.")

    monkeypatch.setattr(azure_pf_router, "generate_annual_report", no_data)
    with pytest.raises(HTTPException) as error:
        azure_pf_router.download_annual_report(2026)
    assert error.value.status_code == 404


def test_descarga_reporte_mca_devuelve_archivo_xlsx(monkeypatch, tmp_path):
    report_path = tmp_path / "azure_mca_2026.xlsx"
    report_path.write_bytes(b"test-xlsx")
    monkeypatch.setattr(
        azure_mca_router,
        "generate_annual_report",
        lambda year: report_path,
    )

    response = azure_mca_router.download_mca_annual_report(2026)
    assert response.media_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "azure_mca_2026.xlsx" in response.headers["content-disposition"]
    asyncio.run(response.background())
    assert not report_path.exists()


def test_descarga_reporte_mca_sin_datos_responde_404(monkeypatch):
    def no_data(year):
        raise NoMcaReportDataError(f"No hay períodos MCA cargados para {year}.")

    monkeypatch.setattr(azure_mca_router, "generate_annual_report", no_data)
    with pytest.raises(HTTPException) as error:
        azure_mca_router.download_mca_annual_report(2026)
    assert error.value.status_code == 404
