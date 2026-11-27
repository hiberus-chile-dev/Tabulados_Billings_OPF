import json
from decimal import Decimal, InvalidOperation
from typing import Any

from prefactura.config import (
    HUAWEI_TFC_DEFAULT_MARGIN_OVERRIDES,
    HUAWEI_TFC_DEFAULT_MARGIN_PCT,
)
from prefactura.servicios.huawei_tfc.ingesta.lector import HuaweiValidationError


def parse_margin(value: Any, label: str) -> Decimal:
    if isinstance(value, bool):
        raise HuaweiValidationError(f"{label} debe ser un número entre 0 y 1, sin incluir 1.")
    try:
        margin = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise HuaweiValidationError(
            f"{label} debe ser un número entre 0 y 1, sin incluir 1."
        ) from exc
    if not margin.is_finite() or margin < 0 or margin >= 1:
        raise HuaweiValidationError(f"{label} debe ser mayor o igual a 0 y menor que 1.")
    return margin


def parse_margin_overrides(raw: str) -> dict[str, Decimal]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HuaweiValidationError("margin_overrides debe ser un objeto JSON válido.") from exc
    if not isinstance(parsed, dict):
        raise HuaweiValidationError("margin_overrides debe ser un objeto JSON de cuenta a margen.")
    result: dict[str, Decimal] = {}
    for account, margin in parsed.items():
        if not isinstance(account, str) or not account:
            raise HuaweiValidationError("Las claves de margin_overrides deben ser nombres de cuenta.")
        result[account] = parse_margin(margin, f"El margen para '{account}'")
    return result


def default_margin_settings() -> tuple[Decimal, dict[str, Decimal]]:
    try:
        default_margin = parse_margin(
            HUAWEI_TFC_DEFAULT_MARGIN_PCT,
            "HUAWEI_TFC_DEFAULT_MARGIN_PCT",
        )
        default_overrides = parse_margin_overrides(HUAWEI_TFC_DEFAULT_MARGIN_OVERRIDES)
    except HuaweiValidationError as exc:
        raise RuntimeError(f"Configuración Huawei inválida: {exc}") from exc
    return default_margin, default_overrides
