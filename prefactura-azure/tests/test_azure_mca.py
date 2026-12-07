import asyncio
from io import BytesIO

from fastapi import UploadFile
from openpyxl import Workbook, load_workbook
import pytest
from sqlalchemy import select

from prefactura.api.azure_mca import router as mca_router
from prefactura.api.main import app
from prefactura.db.base import Base
from prefactura.db.session import build_engine
from prefactura.servicios.azure_mca.ingesta.lector import (
    McaValidationError,
    read_mca_workbook,
)
from prefactura.servicios.azure_mca.models import McaDetalle, McaPeriodo
from prefactura.servicios.azure_mca.procesamiento import process_mca_file
from prefactura.servicios.azure_mca.reportes import descarga as mca_descarga
from prefactura.servicios.azure_mca.reportes.excel import (
    McaSourceDataUnavailableError,
    export_annual_report,
)


def _source_xlsx(
    *,
    header="CHARGES/CREDITS",
    amount="1.234,56",
    amount_column=17,
    currency="USD",
    second_sheet=False,
):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Data"
    headers = [None] * amount_column
    headers[0] = "SERVICE PERIOD (UTC)"
    headers[1] = "TRANSACTION TYPE"
    headers[amount_column - 2] = "CHARGES/CREDITS CURRENCY"
    headers[amount_column - 1] = header
    worksheet.append(headers)
    values = [None] * amount_column
    values[0] = "1/1/2026 - 31/1/2026"
    values[1] = "Usage"
    values[amount_column - 2] = currency
    values[amount_column - 1] = amount
    worksheet.append(values)
    if second_sheet:
        duplicate = workbook.create_sheet("AnotherData")
        duplicate.append(["CHARGES/CREDITS"])
        duplicate.append([2.0])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_reader_detects_english_header_in_column_q_and_localized_amount():
    workbook = read_mca_workbook(_source_xlsx())
    assert workbook.sheet_name == "Data"
    assert len(workbook.rows) == 1
    assert workbook.rows[0].row_number == 2
    assert workbook.rows[0].amount_usd == 1234.56
    assert workbook.rows[0].service_period == "1/1/2026 - 31/1/2026"
    assert workbook.rows[0].source_data["TRANSACTION TYPE"] == "Usage"
    assert workbook.rows[0].source_data["CHARGES/CREDITS"] == "1.234,56"


def test_reader_accepts_mojibake_spanish_header_in_column_p():
    source = _source_xlsx(
        header="CARGOS O CRÃ‰DITOS",
        amount="12,50",
        amount_column=16,
    )
    workbook = read_mca_workbook(source)
    assert workbook.rows[0].amount_usd == 12.5


def test_reader_preserves_numeric_excel_values_without_locale_reparsing():
    workbook = read_mca_workbook(_source_xlsx(amount=1234.56))
    assert workbook.rows[0].amount_usd == 1234.56


def test_reader_rejects_non_usd_and_ambiguous_source_sheets():
    with pytest.raises(McaValidationError, match="debe ser USD"):
        read_mca_workbook(_source_xlsx(currency="CLP"))
    with pytest.raises(McaValidationError, match="varias hojas candidatas"):
        read_mca_workbook(_source_xlsx(second_sheet=True))


def test_monthly_processing_replaces_period_and_persists_rate(sesion):
    content = _source_xlsx()
    first = process_mca_file(
        sesion,
        content,
        "mca-jan.xlsx",
        2026,
        1,
        0.03,
    )
    assert first["replaced"] is False
    assert first["charges_credits_usd"] == 1234.56
    assert first["grossed_up_usd"] == 1234.56 / 0.97

    second = process_mca_file(
        sesion,
        _source_xlsx(amount="2.000,00"),
        "mca-jan-updated.xlsx",
        2026,
        1,
        0.05,
    )
    assert second["replaced"] is True
    period = sesion.scalar(select(McaPeriodo).where(McaPeriodo.anio == 2026))
    details = sesion.scalars(
        select(McaDetalle).where(McaDetalle.periodo_id == period.id)
    ).all()
    assert period.pct_cargo == 0.05
    assert period.cantidad_filas == 1
    assert len(details) == 1
    assert details[0].cargos_creditos_usd == 2000.0
    assert details[0].datos_origen["CHARGES/CREDITS"] == "2.000,00"


def test_annual_export_has_report_and_monthly_accumulation(sesion, tmp_path):
    process_mca_file(
        sesion,
        _source_xlsx(amount="1.000,00"),
        "jan.xlsx",
        2026,
        1,
        0.03,
    )
    process_mca_file(
        sesion,
        _source_xlsx(amount="2.000,00"),
        "mar.xlsx",
        2026,
        3,
        0.05,
    )

    output = tmp_path / "mca_2026.xlsx"
    export_annual_report(sesion, 2026, output)
    workbook = load_workbook(output, data_only=True)
    assert workbook.sheetnames == ["Reporte", "Acumulado", "Datos"]

    report = workbook["Reporte"]
    assert report.max_row == 7
    assert report["C7"].value == 1000.0
    assert report["E7"].value == 2000.0
    assert report["C6"].value == 0.03
    assert report["E6"].value == 0.05
    assert report["O7"].value == 3000.0
    assert report["O5"].value == pytest.approx(1000.0 / 0.97 + 2000.0 / 0.95)

    accumulated = workbook["Acumulado"]
    assert accumulated["F2"].value == 1000.0
    assert accumulated["F3"].value == 1000.0
    assert accumulated["F4"].value == 3000.0
    assert accumulated["G4"].value == pytest.approx(
        1000.0 / 0.97 + 2000.0 / 0.95
    )

    source_data = workbook["Datos"]
    assert source_data["A2"].value == "2026-01"
    assert source_data["A3"].value == "2026-03"
    headers = {
        source_data.cell(row=1, column=column).value: column
        for column in range(1, source_data.max_column + 1)
    }
    assert source_data.cell(row=2, column=headers["CHARGES/CREDITS"]).value == (
        "1.000,00"
    )
    assert source_data.cell(row=3, column=headers["SERVICE PERIOD (UTC)"]).value == (
        "1/1/2026 - 31/1/2026"
    )


def test_annual_export_requires_reloading_legacy_rows_without_source_data(
    sesion,
    tmp_path,
):
    period = McaPeriodo(anio=2026, mes=1, pct_cargo=0.03, cantidad_filas=1)
    sesion.add(period)
    sesion.flush()
    sesion.add(
        McaDetalle(
            periodo_id=period.id,
            hoja_origen="Data",
            fila_origen=2,
            moneda="USD",
            cargos_creditos_usd=100.0,
            datos_origen=None,
        )
    )
    sesion.flush()

    with pytest.raises(McaSourceDataUnavailableError, match="Vuelve a cargar"):
        export_annual_report(sesion, 2026, tmp_path / "legacy.xlsx")


def test_report_endpoint_returns_conflict_for_legacy_source_data(monkeypatch):
    def raise_missing_source_data(year):
        raise McaSourceDataUnavailableError(f"Faltan datos de {year}.")

    monkeypatch.setattr(
        mca_router,
        "generate_annual_report",
        raise_missing_source_data,
    )
    with pytest.raises(mca_router.HTTPException) as error:
        mca_router.download_mca_annual_report(2026)
    assert error.value.status_code == 409


def test_mca_endpoints_are_registered_in_openapi():
    paths = app.openapi()["paths"]
    assert "/api/v1/mca/process" in paths
    assert "/api/v1/mca/report" in paths


def test_mca_endpoints_process_upload_and_generate_file(
    monkeypatch,
    tmp_path,
):
    database_url = f"sqlite:///{tmp_path / 'mca-api.db'}"
    engine = build_engine(database_url)
    Base.metadata.create_all(engine)
    engine.dispose()
    monkeypatch.setattr(mca_router, "DATABASE_URL", database_url)
    monkeypatch.setattr(mca_descarga, "DATABASE_URL", database_url)

    upload = UploadFile(
        filename="mca-jan.xlsx",
        file=BytesIO(_source_xlsx(amount="1.000,00")),
    )
    result = mca_router.process_mca_endpoint(
        file=upload,
        year=2026,
        month=1,
        charge_pct=0.03,
    )
    assert result["period"] == "2026-01"
    assert result["charges_credits_usd"] == 1000.0

    response = mca_router.download_mca_annual_report(2026)
    assert response.media_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    workbook = load_workbook(response.path, data_only=True)
    assert workbook.sheetnames == ["Reporte", "Acumulado", "Datos"]
    assert workbook["Reporte"]["C7"].value == 1000.0
    asyncio.run(response.background())
