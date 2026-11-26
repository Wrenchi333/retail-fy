"""Identify uploads by their content (magic bytes), not by the browser-supplied type or extension."""

import io
import zipfile
from dataclasses import dataclass
from typing import Literal

Family = Literal["image", "pdf", "sheet", "docx", "text"]


@dataclass(frozen=True)
class FileType:
    family: Family
    mime: str
    ext: str


JPEG = FileType("image", "image/jpeg", "jpg")
PNG = FileType("image", "image/png", "png")
WEBP = FileType("image", "image/webp", "webp")
HEIC = FileType("image", "image/heic", "heic")
PDF = FileType("pdf", "application/pdf", "pdf")
XLSX = FileType("sheet", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx")
XLS = FileType("sheet", "application/vnd.ms-excel", "xls")
CSV = FileType("sheet", "text/csv", "csv")
DOCX = FileType("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx")
TXT = FileType("text", "text/plain", "txt")

ACCEPTED_EXTENSIONS = ".jpg,.jpeg,.png,.webp,.heic,.heif,.pdf,.xlsx,.xls,.csv,.docx,.txt"


class UnsupportedFile(ValueError):
    pass


def _zip_kind(data: bytes) -> FileType | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return None
    if "word/document.xml" in names:
        return DOCX
    if "xl/workbook.xml" in names:
        return XLSX
    return None


def _looks_like_text(data: bytes) -> bool:
    sample = data[:4096]
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # allow legacy 8-bit text (e.g. CSV exported from old billing software)
        printable = sum(32 <= b < 127 or b in (9, 10, 13) or b >= 160 for b in sample)
        return printable / max(len(sample), 1) > 0.9


def detect(data: bytes, filename: str = "") -> FileType:
    """Return the file type or raise UnsupportedFile."""
    name = filename.lower()
    head = data[:16]
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WEBP
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return HEIC
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"PK\x03\x04"):
        kind = _zip_kind(data)
        if kind:
            return kind
        raise UnsupportedFile("This ZIP-based file isn't a Word or Excel document")
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):  # OLE2 compound file (old .xls / .doc)
        if name.endswith(".xls"):
            return XLS
        raise UnsupportedFile("Old .doc files aren't supported — save as .docx or PDF")
    if _looks_like_text(data):
        return CSV if name.endswith(".csv") else TXT
    raise UnsupportedFile("Unsupported file type. Use a photo, PDF, Excel/CSV, Word (.docx) or text file.")
