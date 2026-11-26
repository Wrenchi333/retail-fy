import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class GstRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item: str
    category: str
    hsn: str
    rate: Decimal
    previous_rate: Decimal | None
    note: str | None
    keywords: str | None


class GstRatesOut(BaseModel):
    as_of: date | None
    count: int
    categories: list[str]
    slabs: list[Decimal]
    items: list[GstRateOut]
