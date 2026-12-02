import hashlib
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from prefactura.servicios.azure_pf.models import Cliente, LineaPrefactura, Periodo, Proyecto, ReglaExclusion
from prefactura.servicios.azure_pf.ingesta.esquema import (
    COLUMNAS_ORIGEN,
    DATE_FIELDS,
    DECIMAL_FIELDS,
    INTEGER_FIELDS,
)
from prefactura.servicios.azure_pf.ingesta.lector import read_source


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _database_value(attribute: str, value, row_number: int):
    if value is None or pd.isna(value):
        return None
    if attribute in DECIMAL_FIELDS:
        return Decimal(str(value))
    if attribute in INTEGER_FIELDS:
        numeric_value = Decimal(str(value))
        if numeric_value != numeric_value.to_integral_value():
            raise ValueError(f"Fila {row_number}: {attribute} debe ser un entero")
        return int(numeric_value)
    if attribute in DATE_FIELDS:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return pd.to_datetime(value, errors="raise").date()
    return str(value)


def load_period(
    session: Session,
    path: str | Path,
    year: int,
    month: int,
    percentage: Decimal,
    excluded_customer_ids: list[str] | None = None,
) -> Periodo:
    source = Path(path)
    frame = read_source(source)
    project = session.scalar(select(Proyecto).where(Proyecto.codigo == "azure_general"))
    if project is None:
        project = Proyecto(codigo="azure_general", nombre="Prefactura Azure General")
        session.add(project)
        session.flush()
    period = session.scalar(
        select(Periodo).where(Periodo.proyecto_id == project.id, Periodo.anio == year, Periodo.mes == month)
    )
    if period is None:
        period = Periodo(proyecto_id=project.id, anio=year, mes=month)
        session.add(period)
        session.flush()
    else:
        session.execute(delete(LineaPrefactura).where(LineaPrefactura.periodo_id == period.id))
        session.execute(delete(ReglaExclusion).where(ReglaExclusion.periodo_id == period.id))
    period.pct_ganancia = percentage
    period.archivo_origen = source.name
    period.hash_archivo = _file_hash(source)
    period.fecha_carga = datetime.utcnow()
    customer_cache: dict[str, Cliente] = {}
    for source_index, row in frame.iterrows():
        row_number = int(source_index) + 2
        customer_id = str(row["CustomerId"])
        customer = customer_cache.get(customer_id) or session.scalar(
            select(Cliente).where(Cliente.proyecto_id == project.id, Cliente.customer_id == customer_id)
        )
        if customer is None:
            customer = Cliente(proyecto_id=project.id, customer_id=customer_id, nombre=row["CustomerName"])
            session.add(customer)
            session.flush()
        else:
            customer.nombre = row["CustomerName"]
        customer_cache[customer_id] = customer
        values = {attribute: row.get(header) for _, header, attribute in COLUMNAS_ORIGEN}
        values.update(periodo_id=period.id, cliente_id=customer.id, fila_origen=row_number)
        values["customer_id"] = customer_id
        values["customer_name"] = row["CustomerName"]
        for _, _, attribute in COLUMNAS_ORIGEN:
            if attribute in {"customer_id", "customer_name"}:
                continue
            values[attribute] = _database_value(attribute, values[attribute], row_number)
        session.add(LineaPrefactura(**values))
    for customer_id in excluded_customer_ids or []:
        session.add(ReglaExclusion(periodo_id=period.id, customer_id=customer_id))
    session.flush()
    return period
