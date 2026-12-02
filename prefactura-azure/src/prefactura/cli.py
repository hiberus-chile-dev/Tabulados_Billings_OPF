from decimal import Decimal
from pathlib import Path

import typer

from prefactura.config import DATABASE_URL, DEFAULT_PCT_GANANCIA
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.azure_pf.carga import load_period
from prefactura.servicios.azure_pf.reportes.excel import export_period
from prefactura.servicios.azure_pf.transformacion.porcentajes import parse_percentage

app = typer.Typer(help="Carga y reportes de prefacturas Azure")


@app.command()
def cargar(
    archivo: Path,
    anio: int,
    mes: int,
    salida: Path | None = None,
    porcentaje: str = DEFAULT_PCT_GANANCIA,
):
    """Carga un período desde Excel o CSV y genera su tabulado.

    ARCHIVO es la ruta del Excel/CSV de entrada. Los CSV conservan solo las
    filas con ProductId iniciado en DZH. PORCENTAJE usa formato humano: 7.20
    o 7,20 representa 7,20%%.
    """
    pct_fraction = parse_percentage(porcentaje)
    if salida is None:
        salida = Path("output") / f"reporte_{anio}.xlsx"
    engine = build_engine(DATABASE_URL)
    with session_scope(engine) as session:
        period = load_period(session, archivo, anio, mes, pct_fraction)
        export_period(session, period, salida)
    typer.echo(f"Período {anio}-{mes:02d} procesado: {salida}")


if __name__ == "__main__":
    app()
