import os
from datetime import date

import pytest
import pandas as pd

os.environ["DATABASE_URL"] = (
    "mysql+pymysql://test:test@localhost:3306/BillingOPF?charset=utf8mb4"
)

from prefactura.servicios.azure_pf import models  # noqa: F401
from prefactura.db.base import Base
from prefactura.db.session import build_engine, session_scope
from prefactura.servicios.azure_pf.ingesta.esquema import EXPECTED_HEADERS


@pytest.fixture
def engine():
    eng = build_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def sesion(engine):
    with session_scope(engine) as s:
        yield s


@pytest.fixture
def azure_excel_source(tmp_path):
    rows = []
    for customer_id, customer_name, mpn_id, quantity, subtotal, tax, total in [
        ("customer-1", "Cliente Uno", 12345, 1, 100, 10, 110),
        ("customer-2", "Cliente Dos", 67890, 2, 50, 5, 55),
    ]:
        row = dict.fromkeys(EXPECTED_HEADERS)
        row.update(
            PartnerId="partner-1",
            CustomerId=customer_id,
            CustomerName=customer_name,
            MpnId=mpn_id,
            OrderDate=date(2026, 9, 1),
            ProductId="DZH100",
            UnitPrice=subtotal,
            Quantity=quantity,
            Subtotal=subtotal,
            TaxTotal=tax,
            Total=total,
            Currency="USD",
        )
        rows.append(row)

    source = tmp_path / "azure_source.xlsx"
    with pd.ExcelWriter(source) as writer:
        pd.DataFrame(rows, columns=EXPECTED_HEADERS).to_excel(
            writer, sheet_name="DataSource", index=False
        )
    return source
