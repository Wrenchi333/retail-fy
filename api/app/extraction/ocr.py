"""Tesseract OCR fallback: works offline, used when AI reading is off (and optionally to send cheaper text)."""

import io
import shutil
from functools import lru_cache

from PIL import Image

from app.config import get_settings


@lru_cache
def ocr_available() -> bool:
    try:
        import pytesseract
    except ImportError:
        return False
    cmd = get_settings().tesseract_cmd or shutil.which("tesseract")
    if not cmd:
        return False
    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


@lru_cache
def _languages() -> str:
    import pytesseract

    try:
        langs = set(pytesseract.get_languages(config=""))
    except Exception:
        langs = {"eng"}
    return "+".join(code for code in ("eng", "hin") if code in langs) or "eng"


def image_text(img: Image.Image) -> str:
    import pytesseract

    gray = img.convert("L")
    return pytesseract.image_to_string(gray, lang=_languages(), config="--psm 6")


def ocr_bytes(data: bytes) -> str:
    return image_text(Image.open(io.BytesIO(data)))
