import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.dates import GST_START, today_ist
from app.schemas.auth import Gstin, StateCode

Kind = Literal["sale", "purchase", "expense"]
SupplyType = Literal["intra", "inter"]
PaymentStatus = Literal["paid", "unpaid"]

OptStr = lambda n: Annotated[str, StringConstraints(strip_whitespace=True, max_length=n)] | None  # noqa: E731

EXPENSE_CATEGORIES = [
    "Rent",
    "Salaries",
    "Electricity",
    "Internet & phone",
    "Transport",
    "Packaging",
    "Repairs",
    "Bank charges",
    "Marketing",
    "Other",
]


def _places(value: Decimal, places: int, field: str) -> Decimal:
    if value.as_tuple().exponent < -places:  # type: ignore[operator]
        raise ValueError(f"{field} can have at most {places} decimal places")
    return value


class InvoiceLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    hsn: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9 ]{0,10}$")] | None = None
    qty: Decimal = Field(gt=0, le=Decimal("9999999"))
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)] = "pcs"
    rate_before_gst: Decimal = Field(ge=0, le=Decimal("999999999"))
    gst_percent: Decimal = Field(ge=0, le=40)

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: Decimal) -> Decimal:
        return _places(v, 3, "Quantity")

    @field_validator("rate_before_gst", "gst_percent")
    @classmethod
    def _two(cls, v: Decimal, info) -> Decimal:
        return _places(v, 2, info.field_name.replace("_", " ").capitalize())


class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    invoice_number: OptStr(64) = None
    date: dt.date
    party_name: OptStr(200) = None
    party_gstin: Gstin = None
    party_state_code: StateCode | None = None
    # None = work it out from the shop's state and the party's state.
    supply_type: SupplyType | None = None
    expense_category: OptStr(64) = None
    payment_status: PaymentStatus = "paid"
    due_date: dt.date | None = None
    notes: OptStr(2000) = None
    printed_total: Decimal | None = Field(default=None, ge=0, le=Decimal("999999999999"))
    round_off: Decimal = Field(default=Decimal(0), ge=-10, le=10)
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)
    # Set when saving a reviewed scan: links the stored original file to the invoice.
    upload_id: uuid.UUID | None = None
    # The same bill number from the same party is refused once (409) unless the user confirms.
    allow_duplicate: bool = False

    @field_validator("date")
    @classmethod
    def _date(cls, v: dt.date) -> dt.date:
        if v < GST_START:
            raise ValueError("Date is before GST began (1 Jul 2017)")
        if v > today_ist() + dt.timedelta(days=1):
            raise ValueError("Date is in the future")
        return v

    @field_validator("printed_total", "round_off")
    @classmethod
    def _money(cls, v: Decimal | None) -> Decimal | None:
        return None if v is None else _places(v, 2, "Amount")

    @model_validator(mode="after")
    def _consistency(self):
        if self.party_gstin and self.party_state_code and self.party_gstin[:2] != self.party_state_code:
            raise ValueError("Party GSTIN does not match the party's state")
        if self.due_date and self.due_date < self.date:
            raise ValueError("Due date is before the invoice date")
        if self.kind != "expense":
            self.expense_category = None
        elif not self.expense_category:
            self.expense_category = "Other"
        return self


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID | None
    line_no: int
    name: str
    hsn: str | None
    qty: Decimal
    unit: str
    rate_before_gst: Decimal
    gst_percent: Decimal
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    line_total: Decimal


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: Kind
    invoice_number: str | None
    date: dt.date
    party_name: str | None
    party_gstin: str | None
    expense_category: str | None
    taxable_value: Decimal
    tax_total: Decimal
    grand_total: Decimal
    payment_status: PaymentStatus
    due_date: dt.date | None
    source: str
    overdue: bool = False


class InvoiceOut(InvoiceSummary):
    party_state_code: str | None
    supply_type: SupplyType
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    round_off: Decimal
    printed_total: Decimal | None
    notes: str | None
    upload_id: uuid.UUID | None
    total_mismatch: bool = False
    items: list[InvoiceLineOut]


class InvoiceCounts(BaseModel):
    all: int = 0
    sale: int = 0
    purchase: int = 0
    expense: int = 0


class InvoicePage(BaseModel):
    items: list[InvoiceSummary]
    total: int
    page: int
    page_size: int
    counts: InvoiceCounts
    total_amount: Decimal


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    hsn: str | None
    default_gst_percent: Decimal | None
    unit: str
