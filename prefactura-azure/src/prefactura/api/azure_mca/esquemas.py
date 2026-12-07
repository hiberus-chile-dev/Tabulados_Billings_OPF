from pydantic import BaseModel


class McaProcessResponse(BaseModel):
    period: str
    replaced: bool
    rows_loaded: int
    charges_credits_usd: float
    charge_pct: float
    grossed_up_usd: float
    source_sheet: str
