from pathlib import Path
import tempfile

from sqlalchemy import select

from prefactura.config import DATABASE_URL
from prefactura.servicios.azure_pf.models import Periodo, Proyecto
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.azure_pf.reportes.excel import export_period


class NoReportDataError(Exception):
    pass


def generate_annual_report(year: int) -> Path:
    output_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=f"_{year}.xlsx", delete=False) as output:
            output_path = Path(output.name)
        engine = build_engine(DATABASE_URL)
        with session_scope(engine) as session:
            period = session.scalar(
                select(Periodo)
                .join(Proyecto, Periodo.proyecto_id == Proyecto.id)
                .where(Proyecto.codigo == "azure_general", Periodo.anio == year)
                .order_by(Periodo.mes)
                .limit(1)
            )
            if period is None:
                raise NoReportDataError(f"No hay períodos cargados para el año {year}.")
            export_period(session, period, output_path)
        return output_path
    except Exception:
        if output_path is not None:
            output_path.unlink(missing_ok=True)
        raise
    finally:
        if "engine" in locals():
            engine.dispose()
