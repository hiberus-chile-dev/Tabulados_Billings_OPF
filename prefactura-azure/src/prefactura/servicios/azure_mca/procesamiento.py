from datetime import UTC, datetime
import hashlib
import math

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from prefactura.servicios.azure_mca.ingesta.lector import (
    McaValidationError,
    read_mca_workbook,
)
from prefactura.servicios.azure_mca.models import McaDetalle, McaPeriodo


DEFAULT_MCA_CHARGE_PCT = 0.03


def process_mca_file(
    session: Session,
    content: bytes,
    filename: str,
    year: int,
    month: int,
    charge_pct: float = DEFAULT_MCA_CHARGE_PCT,
) -> dict[str, int | float | bool | str]:
    if not 1 <= year <= 9999:
        raise McaValidationError("year debe estar entre 1 y 9999.")
    if not 1 <= month <= 12:
        raise McaValidationError("month debe estar entre 1 y 12.")
    if not math.isfinite(charge_pct) or not 0 <= charge_pct < 1:
        raise McaValidationError("charge_pct debe estar entre 0 y menor que 1.")
    if not filename.lower().endswith(".xlsx"):
        raise McaValidationError("El archivo debe tener extensión .xlsx.")
    workbook = read_mca_workbook(content)

    source_hash = hashlib.sha256(content).hexdigest()
    period = session.scalar(
        select(McaPeriodo).where(
            McaPeriodo.anio == year,
            McaPeriodo.mes == month,
        )
    )
    replaced = period is not None
    if period is None:
        period = McaPeriodo(anio=year, mes=month)
        session.add(period)
        session.flush()
    else:
        session.execute(
            delete(McaDetalle).where(McaDetalle.periodo_id == period.id)
        )

    period.pct_cargo = charge_pct
    period.archivo_origen = filename[:255]
    period.hash_archivo = source_hash
    period.cantidad_filas = len(workbook.rows)
    period.fecha_carga = datetime.now(UTC).replace(tzinfo=None)

    session.add_all(
        [
            McaDetalle(
                periodo_id=period.id,
                hoja_origen=row.sheet_name,
                fila_origen=row.row_number,
                periodo_servicio=row.service_period,
                tipo_transaccion=row.transaction_type,
                moneda="USD",
                cargos_creditos_usd=row.amount_usd,
                datos_origen=row.source_data,
            )
            for row in workbook.rows
        ]
    )
    charges_total = math.fsum(row.amount_usd for row in workbook.rows)
    grossed_up_total = charges_total / (1 - charge_pct)

    return {
        "period": f"{year:04d}-{month:02d}",
        "replaced": replaced,
        "rows_loaded": len(workbook.rows),
        "charges_credits_usd": charges_total,
        "charge_pct": charge_pct,
        "grossed_up_usd": grossed_up_total,
        "source_sheet": workbook.sheet_name,
    }
