import os

import pytest

os.environ["DATABASE_URL"] = (
    "mysql+pymysql://test:test@localhost:3306/BillingOPF?charset=utf8mb4"
)

from prefactura.servicios.azure_pf import models  # noqa: F401
from prefactura.db.base import Base
from prefactura.db.session import build_engine, session_scope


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
