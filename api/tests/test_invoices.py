from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.core.dates import today_ist
from app.core.india import gstin_check_char
from app.services.products import name_key
from tests.conftest import signup

D = Decimal


def gstin(state: str, pan: str = "AAPFU0939F") -> str:
    first = f"{state}{pan}1Z"
    return first + gstin_check_char(first)


def sale(**over) -> dict:
    body = {
        "kind": "sale",
        "invoice_number": "S-1",
        "date": (today_ist() - timedelta(days=2)).isoformat(),
        "party_name": "Walk-in",
        "lines": [
            {"name": "Aashirvaad Atta 5 kg", "hsn": "1101", "qty": "2", "unit": "pcs", "rate_before_gst": "240.00", "gst_percent": "5"},
            {"name": "Coca-Cola 750 ml", "hsn": "2202", "qty": "3", "rate_before_gst": "30", "gst_percent": "40"},
        ],
    }
    body.update(over)
    return body


@pytest.fixture
def owner(client):
    signup(client)  # shop in Maharashtra (27)
    return client


def test_create_computes_totals_server_side(owner):
    # Client-sent totals are not accepted (extra fields forbidden) and are recomputed from the lines.
    assert owner.post("/api/invoices", json={**sale(), "grand_total": "1"}).status_code == 422

    res = owner.post("/api/invoices", json=sale(printed_total="607.00"))
    assert res.status_code == 201, res.text
    inv = res.json()
    assert inv["supply_type"] == "intra"
    assert D(inv["taxable_value"]) == D("570.00")  # 480 + 90
    assert D(inv["cgst"]) == D("30.00")  # 12 + 18
    assert D(inv["sgst"]) == D("30.00")
    assert D(inv["igst"]) == 0
    assert D(inv["grand_total"]) == D("630.00")
    assert inv["total_mismatch"] is True  # printed 607 vs 630 → >1 %
    assert [i["line_no"] for i in inv["items"]] == [1, 2]
    assert all(i["product_id"] for i in inv["items"])
    assert inv["source"] == "manual"


def test_interstate_from_party_gstin(owner):
    res = owner.post("/api/invoices", json=sale(kind="purchase", party_gstin=gstin("24"), printed_total="630.00"))
    inv = res.json()
    assert inv["supply_type"] == "inter" and inv["party_state_code"] == "24"
    assert D(inv["igst"]) == D("60.00") and D(inv["cgst"]) == 0
    assert inv["total_mismatch"] is False


def test_explicit_supply_type_wins(owner):
    inv = owner.post("/api/invoices", json=sale(supply_type="inter")).json()
    assert inv["supply_type"] == "inter"


def test_products_are_matched_fuzzily_and_created_once(owner):
    owner.post("/api/invoices", json=sale())
    second = sale(
        invoice_number="S-2",
        lines=[
            {"name": "aashirvaad atta 5kg", "hsn": "1101", "qty": "1", "rate_before_gst": "240", "gst_percent": "5"},
            {"name": "Coca Cola 750ml", "hsn": "2202", "qty": "1", "rate_before_gst": "30", "gst_percent": "40"},
            {"name": "Parle-G 800 g", "hsn": "1905", "qty": "1", "rate_before_gst": "90", "gst_percent": "5"},
        ],
    )
    owner.post("/api/invoices", json=second)
    products = owner.get("/api/products").json()
    assert sorted(p["name"] for p in products) == ["Aashirvaad Atta 5 kg", "Coca-Cola 750 ml", "Parle-G 800 g"]
    # Same name, different HSN → a different product.
    owner.post("/api/invoices", json=sale(invoice_number="S-3", lines=[
        {"name": "Aashirvaad Atta 5 kg", "hsn": "1102", "qty": "1", "rate_before_gst": "1", "gst_percent": "5"}]))
    assert len(owner.get("/api/products").json()) == 4
    assert owner.get("/api/products", params={"q": "atta"}).json()[0]["name"] == "Aashirvaad Atta 5 kg"


def test_concurrent_new_product_reuses_the_one_just_created():
    from decimal import Decimal as Dec

    from sqlalchemy import func as f
    from sqlalchemy import select

    from app.db import new_session
    from app.models import Product, Shop
    from app.services.products import ProductMatcher

    with new_session() as s:
        shop = Shop(name="Race", state_code="27")
        s.add(shop)
        s.commit()
    with new_session(shop.id) as first:
        matcher = ProductMatcher(first)
        assert matcher.products == []  # loaded before the other save lands
        with new_session(shop.id) as second:  # another request saves a bill with the same new item
            second.add(Product(name="Sugar 1 kg", name_key=name_key("Sugar 1 kg"), hsn="1701"))
            second.commit()
        p = matcher.match_or_create("Sugar 1 kg", "1701", Dec(5), "kg")
        first.commit()
        assert p.name == "Sugar 1 kg"
        assert first.scalar(select(f.count()).select_from(Product)) == 1


def test_name_key_normalises():
    assert name_key("Aashirvaad Atta 5Kg.") == name_key("aashirvaad  atta 5 kg") == "aashirvaad atta 5 kg"
    assert name_key("Bisleri 1Ltr") == "bisleri 1 l"


def test_expense_lines_do_not_create_products(owner):
    inv = owner.post("/api/invoices", json=sale(kind="expense", expense_category=None, lines=[
        {"name": "Shop rent", "qty": "1", "rate_before_gst": "15000", "gst_percent": "0"}])).json()
    assert inv["expense_category"] == "Other"
    assert inv["items"][0]["product_id"] is None
    assert owner.get("/api/products").json() == []


@pytest.mark.parametrize(
    "over",
    [
        {"date": (today_ist() + timedelta(days=5)).isoformat()},
        {"date": "2017-06-30"},
        {"party_gstin": "27AAPFU0939F1Z0"},
        {"party_gstin": gstin("24"), "party_state_code": "27"},
        {"lines": []},
        {"lines": [{"name": "x", "qty": "0", "rate_before_gst": "1", "gst_percent": "5"}]},
        {"lines": [{"name": "x", "qty": "1.0001", "rate_before_gst": "1", "gst_percent": "5"}]},
        {"lines": [{"name": "x", "qty": "1", "rate_before_gst": "1.005", "gst_percent": "5"}]},
        {"lines": [{"name": "x", "qty": "1", "rate_before_gst": "1", "gst_percent": "41"}]},
        {"due_date": "2017-07-01"},
        {"kind": "refund"},
    ],
)
def test_validation(owner, over):
    assert owner.post("/api/invoices", json=sale(**over)).status_code == 422


def test_update_replaces_lines_and_recomputes(owner):
    inv = owner.post("/api/invoices", json=sale()).json()
    body = sale(lines=[{"name": "Sugar 1 kg", "hsn": "1701", "qty": "10", "rate_before_gst": "40", "gst_percent": "5"}],
                payment_status="unpaid", due_date=date.today().isoformat())
    res = owner.put(f"/api/invoices/{inv['id']}", json=body)
    assert res.status_code == 200, res.text
    out = res.json()
    assert len(out["items"]) == 1 and D(out["grand_total"]) == D("420.00")
    assert out["payment_status"] == "unpaid"


def test_same_bill_twice_needs_confirmation(owner):
    first = owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="PWM/42", party_name="Pune Wholesale Mart")).json()

    # Same number and supplier, written differently → refused with a pointer to the saved bill.
    again = sale(kind="purchase", invoice_number="pwm / 42", party_name="pune wholesale  mart")
    res = owner.post("/api/invoices", json=again)
    assert res.status_code == 409
    detail = res.json()["detail"]
    assert detail["code"] == "duplicate_invoice" and detail["duplicate_of"] == first["id"]
    assert "PWM/42" in detail["message"]

    # Confirmed by the user → saved.
    assert owner.post("/api/invoices", json={**again, "allow_duplicate": True}).status_code == 201

    # Not duplicates: other supplier, other type, or no bill number.
    assert owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="PWM/42", party_name="Other Traders")).status_code == 201
    assert owner.post("/api/invoices", json=sale(kind="expense", invoice_number="PWM/42", party_name="Pune Wholesale Mart")).status_code == 201
    assert owner.post("/api/invoices", json=sale(kind="purchase", invoice_number=None, party_name="Pune Wholesale Mart")).status_code == 201
    assert owner.post("/api/invoices", json=sale(kind="purchase", invoice_number=None, party_name="Pune Wholesale Mart")).status_code == 201


def test_duplicate_only_within_the_same_financial_year(owner):
    bill = dict(kind="purchase", invoice_number="1", party_name="Pune Wholesale Mart")
    owner.post("/api/invoices", json=sale(**bill, date="2025-06-10"))  # FY 2025-26
    assert owner.post("/api/invoices", json=sale(**bill, date="2026-02-01")).status_code == 409  # same FY
    assert owner.post("/api/invoices", json=sale(**bill, date="2026-05-01")).status_code == 201  # numbering restarted in April


def test_duplicate_found_when_only_one_copy_has_the_gstin(owner):
    # Typed in by hand without the GSTIN, then scanned (the AI reads the GSTIN).
    owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="G-7", party_name="Gujarat Agro"))
    res = owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="G-7", party_name="Gujarat Agro", party_gstin=gstin("24")))
    assert res.status_code == 409
    # Same name but a different GSTIN on both copies: a different business, not a duplicate.
    owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="R-1", party_name="Ram Traders", party_gstin=gstin("27")))
    other = sale(kind="purchase", invoice_number="R-1", party_name="Ram Traders", party_gstin=gstin("27", "AAKFR1234Q"))
    assert owner.post("/api/invoices", json=other).status_code == 201


def test_duplicate_matched_by_gstin_when_present(owner):
    g = gstin("24")
    owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="G-1", party_gstin=g, party_name="Gujarat Agro"))
    res = owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="G-1", party_gstin=g, party_name="Gujarat Agro Foods LLP"))
    assert res.status_code == 409


def test_delete(owner):
    inv = owner.post("/api/invoices", json=sale()).json()
    assert owner.delete(f"/api/invoices/{inv['id']}").status_code == 204
    assert owner.get(f"/api/invoices/{inv['id']}").status_code == 404


def test_list_filters_counts_and_pagination(owner):
    t = today_ist()
    for n in range(5):
        owner.post("/api/invoices", json=sale(invoice_number=f"S-{n}", date=(t - timedelta(days=n)).isoformat()))
    owner.post("/api/invoices", json=sale(kind="purchase", invoice_number="P-1", party_name="Pune Wholesale Mart",
                                          payment_status="unpaid", due_date=(t - timedelta(days=1)).isoformat(),
                                          date=(t - timedelta(days=10)).isoformat()))
    owner.post("/api/invoices", json=sale(kind="expense", invoice_number="E-1", party_name="Landlord",
                                          expense_category="Rent", lines=[{"name": "Rent", "qty": "1", "rate_before_gst": "100", "gst_percent": "0"}]))

    page = owner.get("/api/invoices", params={"page_size": 2}).json()
    assert page["total"] == 7 and len(page["items"]) == 2
    assert page["counts"] == {"all": 7, "sale": 5, "purchase": 1, "expense": 1}
    assert page["items"][0]["date"] >= page["items"][1]["date"]

    sales = owner.get("/api/invoices", params={"kind": "sale"}).json()
    assert sales["total"] == 5 and sales["counts"]["all"] == 7

    assert owner.get("/api/invoices", params={"q": "wholesale"}).json()["total"] == 1
    assert owner.get("/api/invoices", params={"q": "rent"}).json()["total"] == 1  # expense category
    assert owner.get("/api/invoices", params={"q": "%"}).json()["total"] == 0

    overdue = owner.get("/api/invoices", params={"overdue": "true"}).json()
    assert overdue["total"] == 1 and overdue["items"][0]["overdue"] is True

    recent = owner.get("/api/invoices", params={"from": (t - timedelta(days=1)).isoformat()}).json()
    assert recent["counts"]["sale"] == 2


def test_other_shop_cannot_see_or_touch_invoice(client):
    signup(client, email="a@example.com")
    inv = client.post("/api/invoices", json=sale()).json()
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get(f"/api/invoices/{inv['id']}").status_code == 404
    assert client.put(f"/api/invoices/{inv['id']}", json=sale()).status_code == 404
    assert client.delete(f"/api/invoices/{inv['id']}").status_code == 404
    assert client.get("/api/invoices").json()["total"] == 0
    assert client.get("/api/products").json() == []
    # Using shop A's product id on shop B's invoice must not link to it.
    a_product = inv["items"][0]["product_id"]
    line = {"product_id": a_product, "name": "Atta", "qty": "1", "rate_before_gst": "1", "gst_percent": "5"}
    out = client.post("/api/invoices", json=sale(lines=[line])).json()
    assert out["items"][0]["product_id"] != a_product
