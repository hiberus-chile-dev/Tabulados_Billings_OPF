from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from prefactura.api.azure_mca.esquemas import McaProcessResponse
from prefactura.config import DATABASE_URL
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.azure_mca.ingesta.lector import McaValidationError
from prefactura.servicios.azure_mca.procesamiento import (
    DEFAULT_MCA_CHARGE_PCT,
    process_mca_file,
)
from prefactura.servicios.azure_mca.reportes.descarga import generate_annual_report
from prefactura.servicios.azure_mca.reportes.excel import (
    McaSourceDataUnavailableError,
    NoMcaReportDataError,
)

router = APIRouter(prefix="/mca", tags=["Prefactura Azure MCA"])


@router.post("/process", response_model=McaProcessResponse)
def process_mca_endpoint(
    file: UploadFile = File(...),
    year: int = Form(..., ge=1, le=9999),
    month: int = Form(..., ge=1, le=12),
    charge_pct: float = Form(DEFAULT_MCA_CHARGE_PCT, ge=0, lt=1),
):
    content = file.file.read()
    engine = build_engine(DATABASE_URL)
    try:
        with session_scope(engine) as session:
            result = process_mca_file(
                session=session,
                content=content,
                filename=file.filename or "",
                year=year,
                month=month,
                charge_pct=charge_pct,
            )
        return result
    except McaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        engine.dispose()


@router.get(
    "/report",
    summary="Descargar el reporte anual MCA y su acumulado mensual",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        },
        404: {"description": "No hay períodos MCA cargados para el año solicitado."},
        409: {
            "description": (
                "Hay detalles antiguos sin datos fuente; deben volver a cargarse "
                "los archivos mensuales."
            )
        },
    },
)
def download_mca_annual_report(year: int = Query(..., ge=1, le=9999)):
    try:
        report_path = generate_annual_report(year)
    except NoMcaReportDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except McaSourceDataUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"azure_mca_{year}.xlsx",
        background=BackgroundTask(report_path.unlink, missing_ok=True),
    )
