"""Invoice totals and GST split. All money is Decimal, rounded half-up to paise.

Per line:   taxable = qty × rate_before_gst
            intra-state: CGST = SGST = taxable × gst% / 2   (each rounded)
            inter-state: IGST = taxable × gst%
Invoice totals are sums of the rounded line values, so they match what is printed line by line.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")
MISMATCH_TOLERANCE = Decimal("0.01")  # 1 %
# GST 2.0 slabs (from 22 Sep 2025): nil, 0.25% (rough diamonds), 3% (gold/silver), 5%, 18%, 40%.
GST_SLABS = tuple(Decimal(x) for x in ("0", "0.25", "3", "5", "18", "40"))

SupplyType = Literal["intra", "inter"]


def money(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineTotals:
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst

    @property
    def line_total(self) -> Decimal:
        return self.taxable_value + self.tax


@dataclass(frozen=True)
class InvoiceTotals:
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    round_off: Decimal

    @property
    def tax_total(self) -> Decimal:
        return self.cgst + self.sgst + self.igst

    @property
    def grand_total(self) -> Decimal:
        return self.taxable_value + self.tax_total + self.round_off


def compute_line(qty: Decimal, rate_before_gst: Decimal, gst_percent: Decimal, supply_type: SupplyType) -> LineTotals:
    taxable = money(Decimal(qty) * Decimal(rate_before_gst))
    pct = Decimal(gst_percent)
    if supply_type == "inter":
        return LineTotals(taxable, ZERO, ZERO, money(taxable * pct / 100))
    half = money(taxable * pct / 200)
    return LineTotals(taxable, half, half, ZERO)


def compute_invoice(lines: Iterable[LineTotals], round_off: Decimal = ZERO) -> InvoiceTotals:
    lines = list(lines)
    return InvoiceTotals(
        taxable_value=sum((line.taxable_value for line in lines), ZERO),
        cgst=sum((line.cgst for line in lines), ZERO),
        sgst=sum((line.sgst for line in lines), ZERO),
        igst=sum((line.igst for line in lines), ZERO),
        round_off=money(round_off),
    )


def rupee_round_off(total: Decimal) -> Decimal:
    """Amount to add so the bill total is a whole rupee (as most Indian bills print it)."""
    return money(total.quantize(Decimal(1), rounding=ROUND_HALF_UP) - total)


def total_mismatch(printed: Decimal | None, computed: Decimal) -> bool:
    """True when the printed total differs from the computed one by more than 1 %."""
    if printed is None:
        return False
    if computed == 0:
        return printed != 0
    return abs(Decimal(printed) - computed) > abs(computed) * MISMATCH_TOLERANCE


def supply_type_for(shop_state_code: str | None, party_state_code: str | None) -> SupplyType:
    """Inter-state (IGST) only when both states are known and differ."""
    if shop_state_code and party_state_code and shop_state_code != party_state_code:
        return "inter"
    return "intra"
