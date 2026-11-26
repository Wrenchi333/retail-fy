import datetime as dt
import hashlib
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import CurrentCtx
from app.config import get_settings
from app.core.rate_limit import RateLimiter
from app.extraction.filetypes import ACCEPTED_EXTENSIONS, UnsupportedFile, detect
from app.extraction.pipeline import run_extraction_job
from app.extraction.preprocess import IMAGE_TYPES, UnreadableFile, sanitize_image
from app.llm import get_provider
from app.models import Invoice, Job, Upload
from app.storage import get_storage

router = APIRouter(prefix="/api", tags=["uploads"])

# Per shop: 100 files per 10 minutes.
upload_limiter = RateLimiter(limit=100, window_seconds=600)


class UploadInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
    created_at: dt.datetime


class JobOut(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    error: str | None
    attempts: int
    created_at: dt.datetime
    upload: UploadInfo
    invoice_id: uuid.UUID | None = None
    result: dict[str, Any] | None = None


class UploadResult(BaseModel):
    filename: str
    accepted: bool
    error: str | None = None
    job: JobOut | None = None
    duplicate_of_invoice_id: uuid.UUID | None = None


class UploadBatch(BaseModel):
    ai_enabled: bool
    results: list[UploadResult]


class ScanConfig(BaseModel):
    ai_enabled: bool
    max_upload_mb: int
    max_files: int
    accept: str


def _job_out(job: Job, upload: Upload, invoice_id: uuid.UUID | None, with_result: bool = True) -> JobOut:
    return JobOut(
        id=job.id,
        status=job.status,  # type: ignore[arg-type]
        error=job.error,
        attempts=job.attempts,
        created_at=job.created_at,
        upload=UploadInfo.model_validate(upload),
        invoice_id=invoice_id,
        result=job.result if with_result and job.status == "done" else None,
    )


def _safe_name(name: str | None) -> str:
    base = (name or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in base if c.isprintable())[:255] or "upload"


@router.get("/scan/config", response_model=ScanConfig)
def scan_config(ctx: CurrentCtx) -> ScanConfig:
    s = get_settings()
    return ScanConfig(ai_enabled=get_provider() is not None, max_upload_mb=s.max_upload_mb, max_files=s.max_files_per_upload, accept=ACCEPTED_EXTENSIONS)


@router.post("/uploads", response_model=UploadBatch, status_code=status.HTTP_201_CREATED)
async def upload_files(ctx: CurrentCtx, background: BackgroundTasks, files: Annotated[list[UploadFile], File()]) -> UploadBatch:
    s = get_settings()
    if not files:
        raise HTTPException(422, "Choose at least one file")
    if len(files) > s.max_files_per_upload:
        raise HTTPException(422, f"Upload at most {s.max_files_per_upload} files at a time")
    key = f"shop:{ctx.shop_id}"
    if upload_limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many uploads — wait a few minutes.")

    limit = s.max_upload_mb * 1024 * 1024
    storage = get_storage()
    results: list[UploadResult] = []
    jobs: list[uuid.UUID] = []
    for f in files:
        name = _safe_name(f.filename)
        data = await f.read(limit + 1)
        if len(data) > limit:
            results.append(UploadResult(filename=name, accepted=False, error=f"File is larger than {s.max_upload_mb} MB"))
            continue
        if not data:
            results.append(UploadResult(filename=name, accepted=False, error="File is empty"))
            continue
        try:
            ftype = detect(data, name)
            if ftype in IMAGE_TYPES:
                data, ftype = sanitize_image(data, ftype)  # strips EXIF (incl. GPS location)
                if not name.lower().endswith(f".{ftype.ext}"):
                    name = f"{name.rsplit('.', 1)[0]}.{ftype.ext}"
        except (UnsupportedFile, UnreadableFile) as e:
            results.append(UploadResult(filename=name, accepted=False, error=str(e)))
            continue

        upload_limiter.hit(key)
        sha = hashlib.sha256(data).hexdigest()
        duplicate = ctx.db.scalar(
            select(Invoice.id).join(Upload, Invoice.upload_id == Upload.id).where(Upload.sha256 == sha).limit(1)
        )
        upload_id = uuid.uuid4()
        storage_key = f"{ctx.shop_id}/{dt.date.today():%Y/%m}/{upload_id}.{ftype.ext}"
        storage.save(storage_key, data, ftype.mime)
        upload = Upload(
            id=upload_id, original_filename=name, content_type=ftype.mime, size_bytes=len(data),
            sha256=sha, storage_key=storage_key, created_by=ctx.user.id,
        )
        ctx.db.add(upload)
        ctx.db.flush()  # the upload row must exist before its job (FK)
        job = Job(upload_id=upload_id, type="extract_invoice", status="queued")
        ctx.db.add(job)
        ctx.db.flush()
        jobs.append(job.id)
        results.append(UploadResult(filename=name, accepted=True, job=_job_out(job, upload, None), duplicate_of_invoice_id=duplicate))

    ctx.db.commit()
    for job_id in jobs:
        background.add_task(run_extraction_job, job_id)
    return UploadBatch(ai_enabled=get_provider() is not None, results=results)


def _jobs_query():
    return (
        select(Job, Upload, Invoice.id)
        .join(Upload, Job.upload_id == Upload.id)
        .outerjoin(Invoice, Invoice.upload_id == Upload.id)
    )


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    ctx: CurrentCtx,
    ids: Annotated[str | None, Query(max_length=2000, description="comma-separated job ids")] = None,
    pending: bool = False,
) -> list[JobOut]:
    """Poll specific jobs (`ids`) or list scans waiting for review (`pending=true`)."""
    stmt = _jobs_query()
    if ids:
        try:
            wanted = [uuid.UUID(x) for x in ids.split(",") if x.strip()][:50]
        except ValueError:
            raise HTTPException(422, "Bad job id") from None
        stmt = stmt.where(Job.id.in_(wanted))
    elif pending:
        since = dt.datetime.now(dt.UTC) - dt.timedelta(days=14)
        stmt = stmt.where(Invoice.id.is_(None), Job.created_at >= since).order_by(Job.created_at.desc()).limit(50)
    else:
        stmt = stmt.order_by(Job.created_at.desc()).limit(20)
    # Lists carry no extraction results (they can be large); fetch one job for its draft.
    return [_job_out(j, u, inv_id, with_result=False) for j, u, inv_id in ctx.db.execute(stmt)]


def _get_job(ctx: CurrentCtx, job_id: uuid.UUID):
    row = ctx.db.execute(_jobs_query().where(Job.id == job_id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found")
    return row


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, ctx: CurrentCtx) -> JobOut:
    job, upload, inv_id = _get_job(ctx, job_id)
    return _job_out(job, upload, inv_id)


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: uuid.UUID, ctx: CurrentCtx, background: BackgroundTasks) -> JobOut:
    job, upload, inv_id = _get_job(ctx, job_id)
    if job.status != "failed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed scans can be retried")
    job.status, job.error, job.result = "queued", None, None
    ctx.db.commit()
    background.add_task(run_extraction_job, job.id)
    return _job_out(job, upload, inv_id)


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_upload(upload_id: uuid.UUID, ctx: CurrentCtx) -> Response:
    upload = ctx.db.get(Upload, upload_id)
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    if ctx.db.scalar(select(Invoice.id).where(Invoice.upload_id == upload_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is attached to a saved invoice — delete the invoice instead")
    key = upload.storage_key
    ctx.db.delete(upload)  # cascades to its job
    ctx.db.commit()
    get_storage().delete(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/uploads/{upload_id}/file")
def upload_file(upload_id: uuid.UUID, ctx: CurrentCtx) -> Response:
    upload = ctx.db.get(Upload, upload_id)
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    data = get_storage().read(upload.storage_key)
    safe = "".join(c for c in upload.original_filename if c.isascii() and c not in '"\\') or "file"
    inline = upload.content_type.startswith("image/") or upload.content_type in ("application/pdf", "text/plain", "text/csv")
    headers = {
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{safe}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=3600",
    }
    if upload.content_type != "application/pdf":
        # Uploaded files are user content: never let them run scripts on our origin.
        # (Chrome's PDF viewer goes blank under a sandbox CSP, so PDFs rely on nosniff + their real type.)
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
    return Response(data, media_type=upload.content_type, headers=headers)
