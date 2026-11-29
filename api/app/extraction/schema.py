"""What the model must return for one invoice (sent to Gemini as the response schema).

Every field is required-but-nullable: Gemini fills each key, using null when the bill doesn't show it.
"""

from typing import Literal

from pydantic import BaseModel, Field


class ExtractedLine(BaseModel):
    name: str = Field(description="Item / service description as printed (English if possible)")
    hsn: str | None = Field(description="HSN or SAC code if printed, digits only")
    qty: float | None = Field(description="Quantity")
    unit: str | None = Field(
        description="Unit the quantity counts (pcs, kg, l, box, nos), from the bill's unit column. "
        "Not the pack size in the item name: 12 x 'Biscuits 800g' is 12 pcs. null if no unit is printed"
    )
    rate_before_gst: float | None = Field(description="Price per unit EXCLUDING GST")
    gst_percent: float | None = Field(description="Total GST rate for the line (CGST+SGST combined, or IGST), e.g. 5 or 18")
    amount: float | None = Field(description="Line amount exactly as printed on the bill")


class ExtractedInvoice(BaseModel):
    kind: Literal["sale", "purchase", "expense"] = Field(
        description="sale if the shop is the seller; purchase if the shop bought goods for resale; "
        "expense for rent, utilities, services, salaries, repairs and other running costs"
    )
    invoice_number: str | None = Field(description="Invoice / bill number")
    date: str | None = Field(description="Invoice date as YYYY-MM-DD (Indian bills are day-first: 05/11/26 = 5 Nov 2026)")
    seller_name: str | None
    seller_gstin: str | None = Field(description="Seller's 15-character GSTIN")
    buyer_name: str | None
    buyer_gstin: str | None = Field(description="Buyer's 15-character GSTIN")
    party_name: str | None = Field(description="The other party from the shop's point of view")
    party_gstin: str | None
    supply_type: Literal["intra", "inter"] | None = Field(description="intra if CGST+SGST charged, inter if IGST charged")
    expense_category: str | None = Field(description="For expenses: Rent, Salaries, Electricity, Internet & phone, Transport, Packaging, Repairs, Bank charges, Marketing or Other")
    line_items: list[ExtractedLine]
    printed_total: float | None = Field(description="Grand total payable as printed, including GST and round-off")
    notes: str | None = Field(description="Anything unclear, handwritten or that needs checking; null if nothing")


def empty_extraction() -> ExtractedInvoice:
    return ExtractedInvoice(
        kind="purchase", invoice_number=None, date=None, seller_name=None, seller_gstin=None, buyer_name=None,
        buyer_gstin=None, party_name=None, party_gstin=None, supply_type=None, expense_category=None,
        line_items=[], printed_total=None, notes=None,
    )
