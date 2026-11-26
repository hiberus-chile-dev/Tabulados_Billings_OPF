import shutil
import tempfile
from pathlib import Path

from fastapi import UploadFile

from prefactura.config import DATABASE_URL
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.azure_pf.carga import load_period
from prefactura.servicios.azure_pf.reportes.excel import export_period
from prefactura.servicios.azure_pf.transformacion.porcentajes import parse_percentage


async def process_uploaded_file(
    file: UploadFile, month: int, year: int, percentage: str
) -> dict[str, str]:
    with tempfile.NamedTemporaryFile(
        suffix=Path(file.filename or ".xlsx").suffix, delete=False
    ) as source:
        shutil.copyfileobj(file.file, source)
        input_path = Path(source.name)
    output_path = Path("output") / f"reporte_{year}.xlsx"
    try:
        engine = build_engine(DATABASE_URL)
        with session_scope(engine) as session:
            period = load_period(
                session,
                input_path,
                year,
                month,
                parse_percentage(percentage),
            )
            export_period(session, period, output_path)
        return {"output_path": str(output_path)}
    finally:
        input_path.unlink(missing_ok=True)
