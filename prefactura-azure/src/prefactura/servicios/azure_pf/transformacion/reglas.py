from decimal import Decimal

import pandas as pd


def gross_up(total: Decimal, percentage: Decimal) -> Decimal:
    if not Decimal("0") <= percentage < Decimal("1"):
        raise ValueError("El porcentaje debe estar entre 0 y 1, sin incluir 1")
    return total / (Decimal("1") - percentage)


def summarize_by_customer(frame: pd.DataFrame) -> pd.DataFrame:
    summary = (
        frame.groupby(["CustomerId", "CustomerName"], as_index=False, dropna=False)
        .agg(Quantity=("Quantity", "sum"), Total=("Total", "sum"))
        .sort_values("CustomerName")
    )
    return summary
