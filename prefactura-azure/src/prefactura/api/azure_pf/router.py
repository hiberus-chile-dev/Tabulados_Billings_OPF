from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from prefactura.servicios.azure_pf.ingesta.lector import ValidationError
from prefactura.servicios.azure_pf.procesamiento import process_uploaded_file
from prefactura.servicios.azure_pf.reportes.descarga import (
    NoReportDataError,
    generate_annual_report,
)

router = APIRouter()


@router.post("/process")
async def process_file_endpoint(
    file: UploadFile = File(...),
    month: int = Form(...),
    year: int = Form(...),
    percentage: str = Form("7.20"),
):
    try:
        result = await process_uploaded_file(file, month, year, percentage)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Processing completed", "result": result}


@router.get(
    "/report",
    tags=["Prefactura Azure"],
    summary="Descargar el reporte acumulado por año",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        },
        404: {"description": "No hay períodos cargados para el año solicitado."},
    },
)
def download_annual_report(year: int):
    try:
        report_path = generate_annual_report(year)
    except NoReportDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"prefactura_azure_{year}.xlsx",
        background=BackgroundTask(report_path.unlink, missing_ok=True),
    )
