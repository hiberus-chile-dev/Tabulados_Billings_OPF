from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from prefactura.api.huawei_tfc.esquemas import (
    HuaweiPeriodReport,
    HuaweiProcessResponse,
)
from prefactura.config import DATABASE_URL
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.huawei_tfc.ingesta.lector import HuaweiValidationError
from prefactura.servicios.huawei_tfc.models import HuaweiBillingPeriod
from prefactura.servicios.huawei_tfc.procesamiento import process_huawei_file
from prefactura.servicios.huawei_tfc.reportes.consultas import (
    get_period_accounts,
    get_period_totals,
    reconcile_annual_periods,
)
from prefactura.servicios.huawei_tfc.reportes.descarga import generate_annual_report
from prefactura.servicios.huawei_tfc.reportes.excel import (
    HuaweiReportConsistencyError,
    NoHuaweiReportDataError,
)
from sqlalchemy import select

router = APIRouter(
    prefix="/huawei-telefonica",
    tags=["Prefactura Huawei Telefónica Chile"],
)


@router.post("/process", response_model=HuaweiProcessResponse)
def process_huawei_endpoint(
    file: UploadFile = File(...),
    year: int = Form(..., ge=1, le=9999),
    month: int = Form(..., ge=1, le=12),
    default_margin_pct: str | None = Form(None),
    margin_overrides: str | None = Form(None),
):
    engine = build_engine(DATABASE_URL)
    try:
        with session_scope(engine) as session:
            result = process_huawei_file(
                session=session,
                file=file.file,
                filename=file.filename or "",
                year=year,
                month=month,
                default_margin_pct=default_margin_pct,
                margin_overrides=margin_overrides,
            )
        return result
    except HuaweiValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        engine.dispose()


@router.get(
    "/period/{year}/{month}",
    response_model=HuaweiPeriodReport,
    summary="Consultar totales, cuentas y reconciliación de un período",
)
def get_huawei_period(year: int, month: int):
    if not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="month debe estar entre 1 y 12.")
    period_name = f"{year:04d}-{month:02d}"
    engine = build_engine(DATABASE_URL)
    try:
        with session_scope(engine) as session:
            period = session.scalar(
                select(HuaweiBillingPeriod).where(
                    HuaweiBillingPeriod.period == period_name
                )
            )
            if period is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"No hay datos Huawei para el período {period_name}.",
                )
            totals = get_period_totals(session, period.id)
            if totals is None:
                raise RuntimeError(
                    f"No se encontró el resumen persistido para {period_name}."
                )
            reconciliation = reconcile_annual_periods(session, year)
            period_reconciliation = next(
                row for row in reconciliation if row["period"] == period_name
            )
            if period_reconciliation["status"] == "mismatch":
                raise HTTPException(
                    status_code=409,
                    detail=f"La reconciliación de detalle falló para {period_name}.",
                )
            accounts = [
                {
                    "account_name": account.account_name,
                    "customer_id": account.customer_id,
                    "ingresos_usd": account.ingreso_usd,
                    "costos_usd": account.costo_usd,
                    "margen": (
                        (account.ingreso_usd - account.costo_usd) / account.ingreso_usd
                        if account.ingreso_usd
                        else None
                    ),
                    "row_count": account.row_count,
                    "margin_pct_applied": account.margin_pct_applied,
                }
                for account in get_period_accounts(session, period.id)
            ]
            return {
                "period": period.period,
                "source": period.source,
                "totals": {
                    "ingresos_usd": totals.ingresos_usd,
                    "costos_usd": totals.costos_usd,
                    "margen": totals.margen,
                    "account_count": totals.account_count,
                },
                "accounts": accounts,
                "reconciliation": period_reconciliation,
            }
    finally:
        engine.dispose()


@router.get(
    "/report",
    summary="Descargar el reporte anual Huawei",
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
        409: {"description": "La reconciliación de un período no es satisfactoria."},
    },
)
def download_huawei_annual_report(year: int, include_detail: bool = False):
    try:
        report_path = generate_annual_report(year, include_detail)
    except NoHuaweiReportDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HuaweiReportConsistencyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"huawei_telefonica_{year}.xlsx",
        background=BackgroundTask(report_path.unlink, missing_ok=True),
    )
