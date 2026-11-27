"""File detection, preprocessing, model-output validation and the Gemini provider (with a mocked client)."""

import datetime as dt
import io
from decimal import Decimal
from types import SimpleNamespace

import pytest
from google.genai import errors
from PIL import Image

from app.extraction import filetypes as ft
from app.extraction.normalize import normalize
from app.extraction.preprocess import UnreadableFile, prepare, sanitize_image
from app.extraction.schema import ExtractedInvoice, ExtractedLine
from app.llm.base import LLMConfigError, LLMError, ShopContext
from app.llm.gemini import GeminiProvider
from tests import files
from tests.test_invoices import gstin

SHOP_GSTIN = gstin("27", "BPLPP5521H")
SHOP = ShopContext("Shree Ganesh Kirana Stores", None, SHOP_GSTIN, "27", "Maharashtra")
TODAY = dt.date(2026, 11, 26)


# ---- file types --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("data", "name", "expected"),
    [
        (files.jpeg_with_gps(), "bill.jpg", ft.JPEG),
        (files.png(), "x.bin", ft.PNG),  # content wins over extension
        (files.text_pdf(["hi"]), "bill.pdf", ft.PDF),
        (files.xlsx([["a", 1]]), "sheet.xlsx", ft.XLSX),
        (files.docx(["hello"]), "bill.docx", ft.DOCX),
        (b"Item,Qty\nSugar,2\n", "bill.csv", ft.CSV),
        ("चीनी 2 kg\n".encode(), "note.txt", ft.TXT),
    ],
)
def test_detect(data, name, expected):
    assert ft.detect(data, name) == expected


@pytest.mark.parametrize(
    "data",
    [b"MZ\x90\x00\x03\x00\x00\x00" + bytes(range(256)) * 4, b"\x00\x01\x02\x03" * 100, b"PK\x03\x04garbage"],
)
def test_detect_rejects_other_files(data):
    with pytest.raises(ft.UnsupportedFile):
        ft.detect(data, "evil.pdf")


def test_heic_detected_and_converted():
    pillow_heif = pytest.importorskip("pillow_heif")
    buf = io.BytesIO()
    try:
        pillow_heif.from_pillow(Image.new("RGB", (32, 16), "blue")).save(buf, quality=50)
    except Exception:
        pytest.skip("HEIC encoder not available in this build")
    data = buf.getvalue()
    assert ft.detect(data, "IMG_0001.HEIC") == ft.HEIC
    stored, kind = sanitize_image(data, ft.HEIC)
    assert kind == ft.JPEG and Image.open(io.BytesIO(stored)).size == (32, 16)


# ---- images: EXIF location stripped, rotation applied -------------------------------------------------------------

def test_sanitize_strips_exif_and_gps_but_keeps_rotation():
    raw = files.jpeg_with_gps(size=(40, 20), orientation=6)
    assert Image.open(io.BytesIO(raw)).getexif().get_ifd(0x8825)  # GPS present before
    clean, kind = sanitize_image(raw, ft.JPEG)
    img = Image.open(io.BytesIO(clean))
    assert kind == ft.JPEG
    assert len(img.getexif()) == 0 and not img.getexif().get_ifd(0x8825)
    assert img.size == (20, 40)  # rotated upright, so no Orientation tag is needed


def test_big_phone_photo_is_decoded_small_and_stored_at_3000px():
    from app.extraction import preprocess

    raw = files.jpeg_with_gps(size=(8000, 6000), orientation=6)  # 48 MP, rotated 90°
    import unittest.mock as um

    from PIL import JpegImagePlugin

    seen = []
    real_draft = JpegImagePlugin.JpegImageFile.draft

    def spy(self, mode, size):
        out = real_draft(self, mode, size)
        seen.append(self.size)  # size the JPEG decoder will actually produce
        return out

    with um.patch.object(JpegImagePlugin.JpegImageFile, "draft", spy):
        clean, kind = sanitize_image(raw, ft.JPEG)
    assert seen and max(seen[0]) <= 4080  # decoded at half scale or less, never 8000 px
    img = Image.open(io.BytesIO(clean))
    assert kind == ft.JPEG and img.size == (2250, 3000)  # upright and capped
    assert len(img.getexif()) == 0
    doc = prepare(raw, ft.JPEG)
    assert max(Image.open(io.BytesIO(doc.images[0][0])).size) == preprocess.MAX_LLM_SIDE


def test_non_jpeg_is_shrunk_before_rotating_and_converting(monkeypatch):
    # HEIC/PNG decode at full size; the copies made by rotate/convert must be of the small image.
    from app.extraction import preprocess

    sizes = []
    real = preprocess.ImageOps.exif_transpose

    def spy(img, *a, **k):
        sizes.append(img.size)
        return real(img, *a, **k)

    monkeypatch.setattr(preprocess.ImageOps, "exif_transpose", spy)
    clean, kind = sanitize_image(files.png(size=(4000, 1000)), ft.PNG)  # RGBA → flattened to RGB
    assert sizes == [(3000, 750)]
    assert Image.open(io.BytesIO(clean)).size == (3000, 750) and kind == ft.PNG


def test_oversized_non_jpeg_is_refused(monkeypatch):
    from app.extraction import preprocess

    monkeypatch.setattr(preprocess, "MAX_PIXELS", 100)
    with pytest.raises(UnreadableFile, match="too large"):
        sanitize_image(files.png(size=(20, 20)), ft.PNG)


def test_transparent_png_flattened_and_large_image_resized_for_model():
    doc = prepare(files.png(size=(4000, 1000)), ft.PNG)
    img = Image.open(io.BytesIO(doc.images[0][0]))
    assert img.format == "JPEG" and max(img.size) == 1800


# ---- documents -----------------------------------------------------------------------------------------------------

def test_text_pdf_sends_text():
    lines = ["TAX INVOICE  No: PWM/2611/042", "Pune Wholesale Mart GSTIN 27AAFCP4821K1Z5", "Sugar 50 kg @ 40.00",
             "Toor Dal 25 kg @ 120.00", "Taxable 5000.00 CGST 2.5% SGST 2.5%", "Grand Total 5250.00"] * 2
    doc = prepare(files.text_pdf(lines), ft.PDF)
    assert doc.pdf is None and "Toor Dal" in doc.text and "--- Page 1 ---" in doc.text


def test_scanned_pdf_sends_pdf():
    data = files.scanned_pdf()
    doc = prepare(data, ft.PDF)
    assert doc.text is None and doc.pdf == data
    assert any("Scanned" in n for n in doc.notes)


def test_xlsx_csv_docx_txt_become_text():
    x = prepare(files.xlsx([["Item", "Qty", "Rate"], ["Sugar", 2, 40.5], [None, None, None], ["Atta", 1, 228]]), ft.XLSX)
    assert "Item,Qty,Rate" in x.text and "Atta,1,228" in x.text and ",,\n" not in x.text
    d = prepare(files.docx(["Invoice 12"], [["Item", "Qty"], ["Ghee", "2"]]), ft.DOCX)
    assert "Invoice 12" in d.text and "Ghee | 2" in d.text
    c = prepare("Item,Qty\nSugar,2\n".encode("cp1252"), ft.CSV)
    assert c.text.startswith("Item,Qty")
    t = prepare("चीनी 2 kg".encode(), ft.TXT)
    assert "चीनी" in t.text


def test_empty_or_broken_files_are_rejected():
    with pytest.raises(UnreadableFile):
        prepare(b"   \n ", ft.TXT)
    with pytest.raises(UnreadableFile):
        prepare(b"\xff\xd8\xff not really a jpeg", ft.JPEG)
    with pytest.raises(UnreadableFile):
        prepare(b"%PDF-1.4 broken", ft.PDF)


# ---- normalising the model's output ------------------------------------------------------------------------------

def line(name="Sugar 1 kg", qty=10.0, rate=40.0, gst=5.0, hsn="1701", amount=None, unit="kg"):
    return ExtractedLine(name=name, hsn=hsn, qty=qty, unit=unit, rate_before_gst=rate, gst_percent=gst, amount=amount)


def extracted(**over) -> ExtractedInvoice:
    base = dict(
        kind="purchase", invoice_number="PWM/42", date="2026-11-20",
        seller_name="Pune Wholesale Mart", seller_gstin=gstin("27", "AAFCP4821K"),
        buyer_name="Shree Ganesh Kirana Stores", buyer_gstin=SHOP_GSTIN,
        party_name="Pune Wholesale Mart", party_gstin=gstin("27", "AAFCP4821K"),
        supply_type="intra", expense_category=None, line_items=[line()], printed_total=420.0, notes=None,
    )
    base.update(over)
    return ExtractedInvoice(**base)


def test_purchase_from_same_state():
    r = normalize(extracted(), SHOP, TODAY)
    d = r.draft
    assert d["kind"] == "purchase" and d["party_name"] == "Pune Wholesale Mart"
    assert d["party_state_code"] == "27" and d["supply_type"] == "intra"
    assert d["lines"] == [{"name": "Sugar 1 kg", "hsn": "1701", "qty": "10", "unit": "kg", "rate_before_gst": "40.00", "gst_percent": "5"}]
    assert r.computed_total == Decimal("420.00") and not r.mismatch and r.warnings == []


def test_shop_as_seller_is_a_sale_even_if_model_said_purchase():
    r = normalize(extracted(kind="purchase", seller_name="Shree Ganesh Kirana Stores", seller_gstin=SHOP_GSTIN,
                            buyer_name="Hotel Sai", buyer_gstin=gstin("27", "AAKFH1234Q")), SHOP, TODAY)
    assert r.draft["kind"] == "sale" and r.draft["party_name"] == "Hotel Sai"
    assert r.draft["party_gstin"] == gstin("27", "AAKFH1234Q")


def test_shop_name_match_without_gstin():
    shop = ShopContext("Shree Ganesh Kirana Stores", None, None, "27", "Maharashtra")
    r = normalize(extracted(kind="sale", buyer_name="Shree Ganesh Kirana Store", buyer_gstin=None), shop, TODAY)
    assert r.draft["kind"] == "purchase"


def test_other_state_supplier_forces_igst_and_warns():
    g = gstin("24", "AAKFG2290D")
    r = normalize(extracted(seller_gstin=g, party_gstin=g, supply_type="intra"), SHOP, TODAY)
    assert r.draft["supply_type"] == "inter" and r.draft["party_state_code"] == "24"
    assert any("IGST" in w for w in r.warnings)


def test_invalid_gstin_dropped_with_warning():
    r = normalize(extracted(seller_gstin="27AAFCP4821K1Z0", party_gstin="27AAFCP4821K1Z0"), SHOP, TODAY)
    assert r.draft["party_gstin"] is None
    assert any("looks wrong" in w for w in r.warnings)


def test_gst_inclusive_rates_are_converted():
    r = normalize(extracted(line_items=[line(qty=1, rate=118.0, gst=18.0, name="Detergent")], printed_total=118.0), SHOP, TODAY)
    assert r.draft["lines"][0]["rate_before_gst"] == "100.00"
    assert not r.mismatch and any("GST-inclusive" in w for w in r.warnings)


def test_small_difference_becomes_round_off():
    r = normalize(extracted(line_items=[line(qty=3, rate=33.33, gst=5)], printed_total=105.0), SHOP, TODAY)
    assert r.draft["round_off"] == "0.01" and r.computed_total == Decimal("105.00") and not r.mismatch


def test_mismatch_flagged():
    r = normalize(extracted(printed_total=500.0), SHOP, TODAY)
    assert r.mismatch and any("differs" in w for w in r.warnings)


def test_small_gap_under_one_percent_still_noted():
    r = normalize(extracted(printed_total=417.0), SHOP, TODAY)  # computed 420.00, 0.7 % off
    assert not r.mismatch and r.draft["round_off"] == "0.00"
    assert any("₹3.00 away" in w for w in r.warnings)


@pytest.mark.parametrize(
    ("raw", "expected", "warns"),
    [("05/11/2026", "2026-11-05", False), ("2026-11-20", "2026-11-20", False), ("5-Nov-2026", "2026-11-05", False),
     ("2027-01-01", "2026-11-26", True), (None, "2026-11-26", True), ("garbage", "2026-11-26", True)],
)
def test_dates(raw, expected, warns):
    r = normalize(extracted(date=raw), SHOP, TODAY)
    assert r.draft["date"] == expected
    assert any("date" in w.lower() for w in r.warnings) is warns


def test_missing_values_are_filled_and_flagged():
    items = [
        ExtractedLine(name="Maggi", hsn="19 02", qty=None, unit=None, rate_before_gst=None, gst_percent=None, amount=168.0),
        ExtractedLine(name="Old stock", hsn=None, qty=2, unit="PCS", rate_before_gst=10, gst_percent=12, amount=None),
        ExtractedLine(name="", hsn=None, qty=None, unit=None, rate_before_gst=None, gst_percent=None, amount=None),
    ]
    r = normalize(extracted(line_items=items, printed_total=None), SHOP, TODAY)
    l1, l2 = r.draft["lines"]
    assert (l1["qty"], l1["rate_before_gst"], l1["gst_percent"], l1["hsn"], l1["unit"]) == ("1", "168.00", "0", "1902", "pcs")
    assert l2["unit"] == "pcs"
    text = " ".join(r.warnings)
    assert "GST rate not shown" in text and "pre-GST-2.0" in text and "No printed total" in text
    assert "quantity" not in text  # single-amount lines default to 1 quietly


def test_quantity_inferred_from_amount_and_rate():
    items = [ExtractedLine(name="Rice", hsn=None, qty=None, unit="kg", rate_before_gst=50, gst_percent=5, amount=125)]
    r = normalize(extracted(line_items=items, printed_total=131.25), SHOP, TODAY)
    assert r.draft["lines"][0]["qty"] == "2.5" and not r.mismatch


def test_expense_category_mapped():
    r = normalize(extracted(kind="expense", expense_category="electricity"), SHOP, TODAY)
    assert r.draft["kind"] == "expense" and r.draft["expense_category"] == "Electricity"
    r = normalize(extracted(kind="expense", expense_category="Tea for staff"), SHOP, TODAY)
    assert r.draft["expense_category"] == "Other"


def test_draft_is_accepted_by_the_invoice_api_schema():
    from app.schemas.invoice import InvoiceIn

    r = normalize(extracted(), SHOP, TODAY)
    InvoiceIn.model_validate(r.draft)  # no exception


# ---- Gemini provider with a mocked client ------------------------------------------------------------------------

class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def provider(responses) -> tuple[GeminiProvider, FakeModels]:
    models = FakeModels(responses)
    return GeminiProvider(api_key="test", model="gemini-test", client=SimpleNamespace(models=models)), models


def test_gemini_request_shape_and_parsing():
    from app.extraction.preprocess import PreparedDoc

    good = extracted().model_dump_json()
    p, models = provider([SimpleNamespace(parsed=None, text=good)])
    doc = PreparedDoc(family="pdf", pdf=b"%PDF-1.4 scanned", images=[(b"jpg", "image/jpeg")])
    out = p.extract_invoice(doc, SHOP)
    assert out.invoice_number == "PWM/42"
    call = models.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema is ExtractedInvoice
    assert call["config"].temperature == 0
    assert SHOP_GSTIN in call["config"].system_instruction and "Maharashtra" in call["config"].system_instruction
    mimes = [getattr(getattr(part, "inline_data", None), "mime_type", None) for part in call["contents"]]
    assert "application/pdf" in mimes and "image/jpeg" in mimes


def test_gemini_parsed_object_used_directly():
    obj = extracted()
    p, _ = provider([SimpleNamespace(parsed=obj, text=None)])
    from app.extraction.preprocess import PreparedDoc

    assert p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP) is obj


@pytest.mark.parametrize("bad", ['{"kind": "refund"}', "not json", '{"kind": "sale"}', ""])
def test_gemini_bad_json_rejected(bad):
    from app.extraction.preprocess import PreparedDoc

    p, _ = provider([SimpleNamespace(parsed=None, text=bad)])
    with pytest.raises(LLMError):
        p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP)


def _client_error(code):
    return errors.ClientError(code, {"error": {"code": code, "message": "x", "status": "X"}})


def test_gemini_error_mapping_and_retry(monkeypatch):
    from app.extraction.preprocess import PreparedDoc

    monkeypatch.setattr("app.llm.gemini.time.sleep", lambda s: None)
    doc = PreparedDoc(family="text", text="bill")

    p, _ = provider([_client_error(401)])
    with pytest.raises(LLMConfigError):
        p.extract_invoice(doc, SHOP)

    p, models = provider([_client_error(429), errors.ServerError(503, {"error": {"code": 503, "message": "x", "status": "X"}}),
                          SimpleNamespace(parsed=extracted(), text=None)])
    assert p.extract_invoice(doc, SHOP).invoice_number == "PWM/42"
    assert len(models.calls) == 3

    p, _ = provider([_client_error(429)] * 3)
    with pytest.raises(LLMError) as e:
        p.extract_invoice(doc, SHOP)
    assert "busy" in str(e.value)


def test_gemini_falls_back_to_next_model_when_overloaded(monkeypatch):
    from app.extraction.preprocess import PreparedDoc

    monkeypatch.setattr("app.llm.gemini.time.sleep", lambda s: None)
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    models = FakeModels([overloaded, SimpleNamespace(parsed=extracted(), text=None)])
    p = GeminiProvider(api_key="t", model="main", fallbacks=["backup"], client=SimpleNamespace(models=models))
    out = p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP)
    assert out.invoice_number == "PWM/42"
    # Overloaded -> straight to the fallback (no slow retries while another model is available).
    assert [c["model"] for c in models.calls] == ["main", "backup"]
    assert p.last_model == "backup"

    # Out of quota on every model -> clear message, no retries.
    quota = errors.ClientError(429, {"error": {"code": 429, "message": "You exceeded your current quota", "status": "RESOURCE_EXHAUSTED"}})
    models = FakeModels([quota, quota])
    p = GeminiProvider(api_key="t", model="main", fallbacks=["backup"], client=SimpleNamespace(models=models))
    with pytest.raises(LLMError) as e:
        p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP)
    assert "quota" in str(e.value) and len(models.calls) == 2

    # A rejected key is not retried on other models.
    models = FakeModels([_client_error(403)])
    p = GeminiProvider(api_key="t", model="main", fallbacks=["backup"], client=SimpleNamespace(models=models))
    with pytest.raises(LLMConfigError):
        p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP)
    assert len(models.calls) == 1


def test_thinking_level_sent_and_dropped_when_unsupported():
    from app.extraction.preprocess import PreparedDoc

    bad = errors.ClientError(400, {"error": {"code": 400, "message": "Thinking level LOW is not supported for this model.", "status": "INVALID_ARGUMENT"}})
    models = FakeModels([bad, SimpleNamespace(parsed=extracted(), text=None)])
    p = GeminiProvider(api_key="t", model="m", thinking_level="low", client=SimpleNamespace(models=models))
    p.extract_invoice(PreparedDoc(family="text", text="bill"), SHOP)
    first, second = (c["config"].thinking_config for c in models.calls)
    assert first.thinking_level is not None and second is None
