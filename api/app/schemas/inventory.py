import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class StockLineOut(BaseModel):
    product_id: uuid.UUID
    name: str
    unit: str
    in_stock: Decimal
    avg_cost: Decimal | None
    stock_value: Decimal | None
    last_sold: dt.date | None
    expected_daily: float | None
    days_left: float | None
    status: Literal["out", "low", "ok"]


class InventoryOut(BaseModel):
    today: dt.date
    stock_value: Decimal
    low_count: int
    out_count: int
    forecast_message: str | None
    items: list[StockLineOut]


class AdjustmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    qty: Decimal = Field(ge=Decimal("-9999999"), le=Decimal("9999999"))  # + adds stock, − removes it
    reason: Literal["opening", "damaged", "lost", "count", "other"]
    date: dt.date | None = None  # default today
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("Quantity can't be zero")
        if v.as_tuple().exponent < -3:
            raise ValueError("Quantity can have at most 3 decimal places")
        return v


class AdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    date: dt.date
    qty: Decimal
    reason: str
    note: str | None
