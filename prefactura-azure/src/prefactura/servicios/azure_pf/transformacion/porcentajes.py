from decimal import Decimal, InvalidOperation


def parse_percentage(value: str | Decimal) -> Decimal:
    """Convierte 7.20 a 0.0720; conserva compatibilidad con 0.0720."""
    try:
        percentage = Decimal(str(value).replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"Porcentaje inválido: {value!r}") from None
    if Decimal("0") <= percentage < Decimal("1"):
        return percentage
    if not Decimal("0") <= percentage < Decimal("100"):
        raise ValueError("El porcentaje debe estar entre 0 y 100")
    return percentage / Decimal("100")
