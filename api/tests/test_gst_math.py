from decimal import Decimal as D

import pytest

from app.core.india import gstin_check_char, gstin_problem, is_valid_gstin
from app.services.gst_math import (
    compute_invoice,
    compute_line,
    money,
    rupee_round_off,
    supply_type_for,
    total_mismatch,
)


def test_intra_state_line_splits_cgst_sgst():
    t = compute_line(D(2), D("100.00"), D(18), "intra")
    assert t.taxable_value == D("200.00")
    assert (t.cgst, t.sgst, t.igst) == (D("18.00"), D("18.00"), D("0.00"))
    assert t.line_total == D("236.00")


def test_inter_state_line_is_all_igst():
    t = compute_line(D(2), D("100.00"), D(18), "inter")
    assert (t.cgst, t.sgst, t.igst) == (D("0.00"), D("0.00"), D("36.00"))


def test_rounding_is_half_up_per_half():
    # 1 × 10.10 @ 5% → 0.505 tax → each half 0.2525 → 0.25
    t = compute_line(D(1), D("10.10"), D(5), "intra")
    assert (t.cgst, t.sgst) == (D("0.25"), D("0.25"))
    # fractional quantity: 1.25 kg × 99.99 = 124.9875 → 124.99
    assert compute_line(D("1.25"), D("99.99"), D(0), "intra").taxable_value == D("124.99")


def test_gold_rate_and_zero_rate():
    assert compute_line(D(1), D("10000.00"), D(3), "intra").cgst == D("150.00")
    zero = compute_line(D(3), D("28.00"), D(0), "intra")
    assert zero.tax == 0 and zero.line_total == D("84.00")


def test_invoice_totals_sum_rounded_lines():
    lines = [
        compute_line(D(1), D("10.10"), D(5), "intra"),
        compute_line(D(3), D("33.33"), D(18), "intra"),
        compute_line(D(1), D("26.00"), D(40), "intra"),
    ]
    inv = compute_invoice(lines)
    assert inv.taxable_value == D("136.09")
    assert inv.cgst == inv.sgst == D("0.25") + D("9.00") + D("5.20")
    assert inv.tax_total == D("28.90")
    assert inv.grand_total == D("164.99")


def test_round_off_to_rupee():
    assert rupee_round_off(D("164.99")) == D("0.01")
    assert rupee_round_off(D("164.49")) == D("-0.49")
    assert compute_invoice([compute_line(D(1), D("164.49"), D(0), "intra")], D("-0.49")).grand_total == D("164.00")


@pytest.mark.parametrize(
    ("printed", "computed", "flag"),
    [
        (D("101.00"), D("100.00"), False),  # exactly 1 %
        (D("101.01"), D("100.00"), True),
        (D("98.90"), D("100.00"), True),
        (None, D("100.00"), False),
        (D("0.00"), D("0.00"), False),
        (D("5.00"), D("0.00"), True),
    ],
)
def test_total_mismatch_threshold(printed, computed, flag):
    assert total_mismatch(printed, computed) is flag


def test_supply_type_from_states():
    assert supply_type_for("27", "27") == "intra"
    assert supply_type_for("27", "24") == "inter"
    assert supply_type_for("27", None) == "intra"


def test_money_rounds_half_up():
    assert money("2.345") == D("2.35")
    assert money("-2.345") == D("-2.35")


def test_gstin_checksum():
    first14 = "27AAPFU0939F1Z"
    full = first14 + gstin_check_char(first14)
    assert is_valid_gstin(full)
    wrong = full[:-1] + ("A" if full[-1] != "A" else "B")
    assert "checksum" in gstin_problem(wrong)
    assert gstin_problem("27ABC") is not None
    assert "state code" in gstin_problem("99AAPFU0939F1Z" + gstin_check_char("99AAPFU0939F1Z"))


def test_known_real_format_gstin():
    # Published sample GSTIN from GSTN documentation.
    assert is_valid_gstin("27AAPFU0939F1ZV")
