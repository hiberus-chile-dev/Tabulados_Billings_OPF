from decimal import Decimal

import pytest

from prefactura.servicios.azure_pf.transformacion.porcentajes import parse_percentage


@pytest.mark.parametrize(
    ("input_value", "expected"),
    [
        ("7.20", Decimal("0.0720")),
        ("7,20", Decimal("0.0720")),
        ("0.0720", Decimal("0.0720")),
        (Decimal("0"), Decimal("0")),
        ("99.99", Decimal("0.9999")),
    ],
)
def test_parsea_porcentaje_humano(input_value, expected):
    assert parse_percentage(input_value) == expected


def test_rechaza_porcentaje_fuera_de_rango():
    with pytest.raises(ValueError):
        parse_percentage("100")
