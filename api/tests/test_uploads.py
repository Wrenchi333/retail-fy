"""Upload → background extraction → review draft → confirm, through the HTTP API."""

import io
from decimal import Decimal

import pytest
from PIL import Image

from app.extraction.schema import ExtractedInvoice, ExtractedLine
from app.llm.base import LLMError
from tests import files
from tests.conftest import signup
from tests.test_invoices import gstin

SUPPLIER = gstin("24", "AAKFG2290D")


class FakeProvider:
    name = "fake"

    def __init__(self, fail: Exception | None = None):
        self.fail = fail
        self.seen = []

    def extract_invoice(self, doc, shop):
        self.seen.append((doc, shop))
        if self.fail:
            raise self.fail
        return ExtractedInvoice(
            kind="purchase", invoice_number="GAF-77", date="2026-11-20",
            seller_name="Gujarat Agro Foods LLP", seller_gstin=SUPPLIER, buyer_name=shop.name, buyer_gstin=None,
            party_name="Gujarat Agro Foods LLP", party_gstin=SUPPLIER, supply_type="inter", expense_category=None,
            line_items=[ExtractedLine(name="Fortune Sunflower Oil 1 L", hsn="1512", qty=20, unit="pcs",
                                      rate_before_gst=133.5, gst_percent=5, amount=2670)],
            printed_total=2804.0, notes=None,
        )

    def chat_stream(self, *a, **k):  # pragma: no cover
        raise NotImplementedError


@pytest.fixture
def fake(monkeypatch):
    p = FakeProvider()
    monkeypatch.setattr("app.extraction.pipeline.get_provider", lambda: p)
    monkeypatch.setattr("app.api.routes.uploads.get_provider", lambda: p)
    return p


@pytest.fixture
def owner(client):
    signup(client)
    return client


def upload(client, *items):
    return client.post("/api/uploads", files=[("files", item) for item in items])


def test_upload_extract_review_and_save(owner, fake):
    res = upload(owner, ("bill.jpg", files.jpeg_with_gps(), "image/jpeg"))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["ai_enabled"] is True
    r = body["results"][0]
    assert r["accepted"] and r["job"]["status"] == "queued"
    job_id = r["job"]["id"]

    # Background task ran after the response.
    job = owner.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done", job
    result = job["result"]
    assert result["mode"] == "ai" and result["mismatch"] is False
    draft = result["draft"]
    assert draft["kind"] == "purchase" and draft["supply_type"] == "inter" and draft["party_state_code"] == "24"
    assert draft["round_off"] == "0.50"  # 2803.50 → printed 2804

    # The model was sent a resized JPEG and the shop's details.
    doc, shop = fake.seen[0]
    assert doc.images[0][1] == "image/jpeg" and shop.state_code == "27"

    # Stored original has no EXIF/GPS.
    upload_id = job["upload"]["id"]
    stored = owner.get(f"/api/uploads/{upload_id}/file")
    assert stored.status_code == 200 and stored.headers["content-type"] == "image/jpeg"
    assert "sandbox" in stored.headers["content-security-policy"]
    assert len(Image.open(io.BytesIO(stored.content)).getexif()) == 0

    # Pending review list shows it until saved.
    assert [j["id"] for j in owner.get("/api/jobs", params={"pending": "true"}).json()] == [job_id]

    inv = owner.post("/api/invoices", json={**draft, "upload_id": upload_id})
    assert inv.status_code == 201, inv.text
    inv = inv.json()
    assert inv["source"] == "upload" and inv["upload_id"] == upload_id
    assert Decimal(inv["grand_total"]) == Decimal("2804.00") and Decimal(inv["igst"]) == Decimal("133.50")

    assert owner.get("/api/jobs", params={"pending": "true"}).json() == []
    assert owner.get(f"/api/jobs/{job_id}").json()["invoice_id"] == inv["id"]
    # Can't attach the same file twice, or discard it while attached.
    assert owner.post("/api/invoices", json={**draft, "upload_id": upload_id}).status_code == 409
    assert owner.delete(f"/api/uploads/{upload_id}").status_code == 409

    # Uploading the same file again warns about the duplicate.
    again = upload(owner, ("bill-copy.jpg", files.jpeg_with_gps(), "image/jpeg")).json()["results"][0]
    assert again["duplicate_of_invoice_id"] == inv["id"]


def test_many_formats_in_one_batch(owner, fake):
    res = upload(
        owner,
        ("a.pdf", files.text_pdf(["TAX INVOICE"] * 20 + ["Sugar 10 kg 40.00"] * 10), "application/pdf"),
        ("b.pdf", files.scanned_pdf(), "application/pdf"),
        ("c.xlsx", files.xlsx([["Item", "Qty"], ["Sugar", 10]]), "application/octet-stream"),
        ("d.csv", b"Item,Qty\nSugar,10\n", "text/csv"),
        ("e.docx", files.docx(["Bill"], [["Item", "Qty"], ["Sugar", "10"]]), "application/octet-stream"),
        ("f.txt", b"Sugar 10 kg", "text/plain"),
        ("g.png", files.png(), "image/png"),
    ).json()["results"]
    assert all(r["accepted"] for r in res), res
    families = [doc.family for doc, _ in fake.seen]
    assert families == ["pdf", "pdf", "sheet", "sheet", "docx", "text", "image"]
    assert fake.seen[0][0].text and fake.seen[1][0].pdf  # text PDF vs scanned PDF
    ids = ",".join(r["job"]["id"] for r in res)
    polled = owner.get("/api/jobs", params={"ids": ids}).json()
    assert {j["status"] for j in polled} == {"done"} and all(j["result"] is None for j in polled)


def test_rejects_bad_and_oversized_files(owner, fake, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10)
    res = upload(
        owner,
        ("evil.pdf", b"MZ\x90\x00" + bytes(range(256)) * 8, "application/pdf"),
        ("big.pdf", big, "application/pdf"),
        ("empty.jpg", b"", "image/jpeg"),
        ("broken.jpg", b"\xff\xd8\xff\xe0 truncated", "image/jpeg"),
        ("ok.txt", b"Sugar 2 kg", "text/plain"),
    ).json()["results"]
    accepted = {r["filename"]: r["accepted"] for r in res}
    assert accepted == {"evil.pdf": False, "big.pdf": False, "empty.jpg": False, "broken.jpg": False, "ok.txt": True}
    assert "larger than 1 MB" in next(r["error"] for r in res if r["filename"] == "big.pdf")
    assert len(fake.seen) == 1


def test_too_many_files(owner, fake, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_files_per_upload", 2)
    assert upload(owner, *[("x.txt", b"a", "text/plain")] * 3).status_code == 422


def test_failure_then_retry(owner, fake):
    fake.fail = LLMError("The AI service is busy (rate limit). Try again in a minute.")
    job = upload(owner, ("bill.txt", b"Sugar 2 kg 80", "text/plain")).json()["results"][0]["job"]
    j = owner.get(f"/api/jobs/{job['id']}").json()
    assert j["status"] == "failed" and "busy" in j["error"]

    fake.fail = None
    res = owner.post(f"/api/jobs/{job['id']}/retry")
    assert res.status_code == 200
    j = owner.get(f"/api/jobs/{job['id']}").json()
    assert j["status"] == "done" and j["attempts"] == 2
    assert owner.post(f"/api/jobs/{job['id']}/retry").status_code == 409  # only failed jobs


def test_without_ai_gives_blank_draft(owner, monkeypatch):
    monkeypatch.setattr("app.extraction.pipeline.get_provider", lambda: None)
    job = upload(owner, ("bill.txt", b"Sugar 2 kg 80", "text/plain")).json()["results"][0]["job"]
    j = owner.get(f"/api/jobs/{job['id']}").json()
    assert j["status"] == "done"
    assert j["result"]["mode"] == "manual" and j["result"]["draft"]["lines"] == []
    assert j["result"]["source_text"] == "Sugar 2 kg 80"  # shown beside the form to copy from
    assert owner.get("/api/scan/config").json()["ai_enabled"] is False


def test_restart_fails_every_unfinished_job(owner, fake, db):
    from app.extraction.pipeline import fail_interrupted_jobs
    from app.models import Job

    r = upload(owner, ("bill.txt", b"Sugar", "text/plain")).json()["results"][0]
    job = db.get(Job, __import__("uuid").UUID(r["job"]["id"]))
    job.status = "running"  # as if the server died mid-scan a moment ago
    db.commit()
    assert fail_interrupted_jobs() == 1
    j = owner.get(f"/api/jobs/{job.id}").json()
    assert j["status"] == "failed" and "Retry" in j["error"]
    assert owner.post(f"/api/jobs/{job.id}/retry").status_code == 200


def test_discard(owner, fake):
    r = upload(owner, ("bill.txt", b"Sugar", "text/plain")).json()["results"][0]
    upload_id = r["job"]["upload"]["id"]
    assert owner.delete(f"/api/uploads/{upload_id}").status_code == 204
    assert owner.get(f"/api/jobs/{r['job']['id']}").status_code == 404
    assert owner.get(f"/api/uploads/{upload_id}/file").status_code == 404


def test_other_shop_cannot_access_uploads_or_jobs(client, fake):
    signup(client, email="a@example.com")
    r = upload(client, ("bill.txt", b"Sugar", "text/plain")).json()["results"][0]
    job_id, upload_id = r["job"]["id"], r["job"]["upload"]["id"]
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    assert client.get("/api/jobs", params={"ids": job_id}).json() == []
    assert client.get("/api/jobs", params={"pending": "true"}).json() == []
    assert client.get(f"/api/uploads/{upload_id}/file").status_code == 404
    assert client.delete(f"/api/uploads/{upload_id}").status_code == 404
    assert client.post(f"/api/jobs/{job_id}/retry").status_code == 404
    draft = {"kind": "purchase", "date": "2026-11-20", "lines": [{"name": "x", "qty": "1", "rate_before_gst": "1", "gst_percent": "0"}]}
    assert client.post("/api/invoices", json={**draft, "upload_id": upload_id}).status_code == 409


def test_upload_requires_sign_in(client):
    assert client.post("/api/uploads", files=[("files", ("a.txt", b"x", "text/plain"))]).status_code == 401
