"""Turn an uploaded file into what the LLM needs (text, images or the PDF itself), and sanitise images for storage."""

import csv
import io
from dataclasses import dataclass, field

from PIL import Image, ImageOps

from app.extraction.filetypes import HEIC, JPEG, PNG, WEBP, FileType

MAX_LLM_SIDE = 1800  # px, longest side sent to the model
MAX_STORED_SIDE = 3000  # px, longest side of the stored copy — plenty to read a bill
MAX_PIXELS = 60_000_000  # largest image decoded at full size (PNG/WEBP/HEIC)
# JPEGs are decoded at 1/2, 1/4 or 1/8 scale ("draft" mode), so even 200 MP phone photos stay small in memory.
MAX_JPEG_PIXELS = 250_000_000
MAX_TEXT = 30_000  # characters sent to the model
MAX_PDF_PAGES = 10
MIN_TEXT_PER_PAGE = 80  # below this a PDF is treated as scanned
MAX_SHEET_ROWS = 300
MAX_SHEET_COLS = 30

Image.MAX_IMAGE_PIXELS = MAX_JPEG_PIXELS // 2  # Pillow refuses anything over twice this (decompression bombs)
try:  # HEIC/HEIF photos from iPhones
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # pragma: no cover - optional on platforms without the wheel
    pass


class UnreadableFile(ValueError):
    pass


@dataclass
class PreparedDoc:
    family: str
    text: str | None = None
    images: list[tuple[bytes, str]] = field(default_factory=list)  # (bytes, mime) for the model
    pdf: bytes | None = None  # scanned PDFs go to the model as-is
    pages: int = 1
    notes: list[str] = field(default_factory=list)


# ---- images ------------------------------------------------------------------------------------------------------

def _open_image(data: bytes, max_side: int) -> Image.Image:
    """Open, rotate upright and shrink to at most `max_side` px — without ever decoding a huge photo at full size."""
    try:
        img = Image.open(io.BytesIO(data))
        pixels = img.size[0] * img.size[1]
        if img.format == "JPEG":
            if pixels > MAX_JPEG_PIXELS:
                raise UnreadableFile("Image is too large")
            img.draft("RGB", (max_side, max_side))  # decode at reduced scale straight from the file
        elif pixels > MAX_PIXELS:
            raise UnreadableFile("Image is too large — save it as a JPEG photo or a smaller image")
        img.load()
    except UnreadableFile:
        raise
    except Image.DecompressionBombError as e:
        raise UnreadableFile("Image is too large") from e
    except Exception as e:
        raise UnreadableFile("Couldn't open this image") from e
    # Shrink first, in place: rotating and converting each make a copy, so they must work on the small image.
    # (HEIC and PNG can't be decoded at reduced scale like JPEG, so this keeps only one full-size buffer.)
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)  # keeps the EXIF rotation tag
    img = ImageOps.exif_transpose(img)  # apply camera rotation, then the EXIF is no longer needed
    if img.mode not in ("RGB", "L"):
        background = Image.new("RGB", img.size, "white")
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
    return img


def sanitize_image(data: bytes, ftype: FileType) -> tuple[bytes, FileType]:
    """Re-encode without any metadata (drops EXIF incl. GPS location), at most 3000 px. HEIC is stored as JPEG."""
    img = _open_image(data, MAX_STORED_SIDE)
    out = io.BytesIO()
    if ftype == PNG:
        img.save(out, "PNG", optimize=True)
        return out.getvalue(), PNG
    if ftype == WEBP:
        img.save(out, "WEBP", quality=90)
        return out.getvalue(), WEBP
    img.convert("RGB").save(out, "JPEG", quality=90, optimize=True)  # JPEG and HEIC
    return out.getvalue(), JPEG


def image_for_llm(img: Image.Image) -> bytes:
    img = img.copy()
    img.thumbnail((MAX_LLM_SIDE, MAX_LLM_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=85)
    return out.getvalue()


# ---- documents ---------------------------------------------------------------------------------------------------

def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _rows_to_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    n = 0
    for row in rows:
        cells = ["" if c is None else str(c).strip() for c in list(row)[:MAX_SHEET_COLS]]
        if not any(cells):
            continue
        w.writerow(cells)
        n += 1
        if n >= MAX_SHEET_ROWS:
            break
    return buf.getvalue()


def _xlsx_text(data: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = [f"## Sheet: {ws.title}\n{_rows_to_csv(ws.iter_rows(values_only=True))}" for ws in wb.worksheets[:5]]
    return "\n".join(parts)


def _xls_text(data: bytes) -> str:
    import xlrd

    book = xlrd.open_workbook(file_contents=data)
    parts = []
    for sheet in book.sheets()[:5]:
        rows = (sheet.row_values(r) for r in range(sheet.nrows))
        parts.append(f"## Sheet: {sheet.name}\n{_rows_to_csv(rows)}")
    return "\n".join(parts)


def _docx_text(data: bytes) -> str:
    import docx

    d = docx.Document(io.BytesIO(data))
    lines = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(lines)


def _pdf(data: bytes, doc: PreparedDoc) -> None:
    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            doc.pages = len(pdf.pages)
            texts = [(p.extract_text() or "") for p in pdf.pages[:MAX_PDF_PAGES]]
    except Exception as e:
        raise UnreadableFile("Couldn't open this PDF (is it password-protected?)") from e
    if doc.pages > MAX_PDF_PAGES:
        doc.notes.append(f"Only the first {MAX_PDF_PAGES} of {doc.pages} pages were read.")
    chars = sum(len(t.strip()) for t in texts)
    if chars >= MIN_TEXT_PER_PAGE * max(1, min(doc.pages, MAX_PDF_PAGES)) * 0.5:
        doc.text = "\n\n".join(f"--- Page {i + 1} ---\n{t}" for i, t in enumerate(texts))
    else:
        doc.pdf = data  # scanned: the model reads the PDF pages directly
        doc.notes.append("Scanned PDF — read from the page images.")


def render_pdf_pages(data: bytes, max_pages: int = 3, scale: float = 2.0) -> list[Image.Image]:
    """Rasterise PDF pages (pypdfium2, no Poppler needed) — used by the OCR fallback."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        return [pdf[i].render(scale=scale).to_pil() for i in range(min(len(pdf), max_pages))]
    finally:
        pdf.close()


def prepare(data: bytes, ftype: FileType) -> PreparedDoc:
    doc = PreparedDoc(family=ftype.family)
    try:
        if ftype.family == "image":
            img = _open_image(data, MAX_LLM_SIDE)
            doc.images.append((image_for_llm(img), "image/jpeg"))
        elif ftype.family == "pdf":
            _pdf(data, doc)
        elif ftype.ext == "xlsx":
            doc.text = _xlsx_text(data)
        elif ftype.ext == "xls":
            doc.text = _xls_text(data)
        elif ftype.family == "docx":
            doc.text = _docx_text(data)
        else:  # csv, txt
            doc.text = _decode(data)
    except UnreadableFile:
        raise
    except Exception as e:
        raise UnreadableFile(f"Couldn't read this {ftype.ext.upper()} file") from e

    if doc.text is not None:
        doc.text = doc.text.strip()
        if not doc.text:
            raise UnreadableFile("The file has no readable text")
        if len(doc.text) > MAX_TEXT:
            doc.text = doc.text[:MAX_TEXT]
            doc.notes.append("Long file — only the first part was read.")
    return doc


IMAGE_TYPES = (JPEG, PNG, WEBP, HEIC)
