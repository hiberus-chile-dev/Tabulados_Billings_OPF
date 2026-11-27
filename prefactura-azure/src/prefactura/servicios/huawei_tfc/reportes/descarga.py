from pathlib import Path
import tempfile

from prefactura.config import DATABASE_URL
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.huawei_tfc.reportes.excel import (
    export_annual_report,
)


def generate_annual_report(year: int, include_detail: bool = False) -> Path:
    output_path: Path | None = None
    engine = build_engine(DATABASE_URL)
    try:
        with tempfile.NamedTemporaryFile(
            suffix=f"_huawei_{year}.xlsx", delete=False
        ) as output:
            output_path = Path(output.name)
        with session_scope(engine) as session:
            export_annual_report(session, year, output_path, include_detail)
        return output_path
    except Exception:
        if output_path is not None:
            output_path.unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()
