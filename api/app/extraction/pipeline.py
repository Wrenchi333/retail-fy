"""Background job: stored upload → prepared document → LLM (or OCR) → validated draft in jobs.result."""

import datetime as dt
import logging
import uuid

from sqlalchemy import update

from app.config import get_settings
from app.core.dates import today_ist
from app.core.india import STATES
from app.db import new_session, scope_session
from app.extraction import ocr
from app.extraction.filetypes import UnsupportedFile, detect
from app.extraction.normalize import manual_draft, normalize
from app.extraction.preprocess import PreparedDoc, UnreadableFile, prepare, render_pdf_pages
from app.llm import LLMError, ShopContext, get_provider
from app.models import Job, Shop, Upload
from app.storage import get_storage

log = logging.getLogger(__name__)
OCR_EXCERPT = 4000


def shop_context(shop: Shop) -> ShopContext:
    return ShopContext(shop.name, shop.legal_name, shop.gstin, shop.state_code, STATES.get(shop.state_code, ""))


def _ocr_text(data: bytes, doc: PreparedDoc) -> str | None:
    if not ocr.ocr_available():
        return None
    try:
        if doc.family == "image":
            return ocr.ocr_bytes(doc.images[0][0])
        if doc.family == "pdf" and doc.pdf:
            return "\n\n".join(ocr.image_text(p) for p in render_pdf_pages(data))
    except Exception:  # OCR is best-effort
        log.exception("OCR failed")
    return None


def extract(data: bytes, filename: str, shop: Shop, today: dt.date | None = None) -> dict:
    """Pure-ish core of the job (easy to test): returns the JSON stored in jobs.result."""
    ftype = detect(data, filename)
    doc = prepare(data, ftype)
    provider = get_provider()
    settings = get_settings()

    # Optional low-cost mode: OCR photos locally and send only the text to the model.
    if provider and settings.ocr_first and doc.family in ("image", "pdf") and not doc.text:
        text = _ocr_text(data, doc)
        if text and len(text.strip()) >= 200:
            doc = PreparedDoc(family=doc.family, text=text.strip(), pages=doc.pages, notes=[*doc.notes, "Read with on-device OCR first."])

    if provider is None:
        text = doc.text or _ocr_text(data, doc)
        result = {
            "mode": "manual",
            "draft": manual_draft(today),
            "warnings": ["AI reading is not set up, so the details weren't filled in. Enter them from the bill."],
            "computed_total": "0.00",
            "printed_total": None,
            "mismatch": False,
            "source_text": (text or "")[:OCR_EXCERPT] or None,
        }
    else:
        extracted = provider.extract_invoice(doc, shop_context(shop))
        result = {
            "mode": "ai",
            "provider": provider.name,
            "model": getattr(provider, "last_model", None),
            **normalize(extracted, shop_context(shop), today).as_result(),
        }
        result["source_text"] = None
    result["file_notes"] = doc.notes
    return result


def run_extraction_job(job_id: uuid.UUID) -> None:
    """Entry point for FastAPI BackgroundTasks. Never raises."""
    with new_session() as db:
        job = db.get(Job, job_id)
        if job is None or job.status not in ("queued",):
            return
        scope_session(db, job.shop_id)
        job.status = "running"
        job.attempts += 1
        job.started_at = dt.datetime.now(dt.UTC)
        job.error = None
        db.commit()

        try:
            upload = db.get(Upload, job.upload_id)
            shop = db.get(Shop, job.shop_id)
            if upload is None or shop is None:
                raise UnreadableFile("The uploaded file is gone.")
            data = get_storage().read(upload.storage_key)
            job.result = extract(data, upload.original_filename, shop, today_ist())
            job.status = "done"
        except (UnsupportedFile, UnreadableFile) as e:
            job.status, job.error = "failed", str(e)
        except LLMError as e:
            job.status, job.error = "failed", str(e)
        except Exception:
            log.exception("Extraction job %s crashed", job_id)
            job.status, job.error = "failed", "Something went wrong reading this file. Try again, or enter it by hand."
        job.finished_at = dt.datetime.now(dt.UTC)
        db.commit()


def fail_interrupted_jobs() -> int:
    """On API start: jobs are in-process background tasks, so any still queued/running were cut off by the
    restart and will never finish. Mark them failed so the user gets a Retry button.
    shortcut: assumes one API instance; with several, a restarting one would fail its siblings' live jobs."""
    with new_session() as db:
        res = db.execute(
            update(Job)
            .where(Job.status.in_(("queued", "running")))
            .values(status="failed", error="Interrupted by a restart — press Retry.")
        )
        db.commit()
        return res.rowcount or 0


__all__ = ["extract", "fail_interrupted_jobs", "run_extraction_job"]
