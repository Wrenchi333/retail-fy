"""Load the official GST documents into the database for the assistant's document search (RAG).

    python -m app.knowledge.ingest            # extract, split, embed and store everything in api/knowledge/
    python -m app.knowledge.ingest --no-embed # store passages only (keyword search works, meaning search doesn't)

api/knowledge/sources.json lists each PDF with its title, publisher, date and source URL, and optionally:
  "tables": true     the PDF is laid out as a table (e.g. Question | Answer): read it cell by cell, row by row,
                     instead of straight across the page, which would mix the columns' words together
  "exclude": [...]   regular expressions; passages matching any are left out (e.g. superseded rules in an older
                     document), with "exclude_reason" saying why
Re-running is safe: a document whose file and settings are unchanged and fully stored is skipped, a changed one is
replaced, and documents removed from the list are deleted. Without an AI key, passages are stored without embeddings and search uses keywords only.
"""

import hashlib
import json
import logging
import re
import sys
import time
from datetime import date
from pathlib import Path

import pdfplumber
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import new_session
from app.knowledge.chunking import split_pages
from app.llm import get_provider
from app.llm.base import LLMProvider
from app.models import KnowledgeChunk, KnowledgeDocument

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
# Gemini's free tier embeds at most 100 passages a minute; stay under it so a full load never hits the limit.
EMBED_PER_MINUTE = 90
log = logging.getLogger(__name__)


class Pacer:
    """Sends at most `limit` items per `window` seconds, sleeping until the window has passed when needed."""

    def __init__(self, limit: int = EMBED_PER_MINUTE, window: float = 61.0, sleep=time.sleep, clock=time.monotonic):
        self.limit, self.window, self.sleep, self.clock = limit, window, sleep, clock
        self.start, self.sent = clock(), 0

    def take(self, n: int) -> None:
        if self.sent + n > self.limit:
            wait = self.window - (self.clock() - self.start)
            if wait > 0:
                log.info("Waiting %.0f s for the embedding rate limit…", wait)
                self.sleep(wait)
            self.start, self.sent = self.clock(), 0
        self.sent += n


def _embed(provider: LLMProvider, texts: list[str], pacer: Pacer) -> list[list[float]]:
    vectors: list[list[float]] = []
    for i in range(0, len(texts), pacer.limit):
        batch = texts[i : i + pacer.limit]
        pacer.take(len(batch))
        vectors.extend(provider.embed(batch, "document"))
    return vectors


def _page_text(page, tables: bool) -> str:
    found = page.find_tables() if tables else []
    if not found:
        return page.extract_text() or ""
    outside = page
    for table in found:
        outside = outside.outside_bbox(table.bbox)  # headings and notes around the tables
    rows = []
    for table in found:
        for row in table.extract():
            cells = [" ".join((c or "").split()) for c in row]
            if any(cells) and "Question" not in cells:  # skip empty and header rows
                rows.append(" ".join(c for c in cells if c))
    return "\n".join([outside.extract_text() or "", *rows])


def _pages(pdf_path: Path, tables: bool = False) -> list[str]:
    logging.getLogger("pdfminer").setLevel(logging.ERROR)  # font warnings from government PDFs are harmless
    with pdfplumber.open(pdf_path) as pdf:
        return [_page_text(page, tables) for page in pdf.pages]


def _is_complete(db: Session, doc: KnowledgeDocument, embed: bool) -> bool:
    if not embed:
        return True
    missing = db.scalar(select(func.count()).where(KnowledgeChunk.document_id == doc.id, KnowledgeChunk.embedding.is_(None)))
    return missing == 0


def ingest(db: Session, provider: LLMProvider | None, directory: Path = KNOWLEDGE_DIR, pacer: Pacer | None = None) -> list[str]:
    """Bring the database in line with sources.json, committing after each document. Returns one report line each."""
    sources = json.loads((directory / "sources.json").read_text(encoding="utf-8"))
    embed = provider is not None
    pacer = pacer or Pacer()
    report = []
    for src in sources:
        path = directory / src["file"]
        exclude = src.get("exclude", [])
        settings = {k: src[k] for k in ("tables", "exclude") if src.get(k)}
        # file + settings, so changing either re-runs it (a document without settings keeps its file-only fingerprint)
        sha = hashlib.sha256(path.read_bytes() + (json.dumps(settings, sort_keys=True).encode() if settings else b"")).hexdigest()
        doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.file == src["file"]))
        if doc and doc.sha256 == sha and _is_complete(db, doc, embed):
            report.append(f"{src['file']}: unchanged, skipped")
            continue
        reuse: dict[str, list[float]] = {}  # passage text -> stored embedding, so unchanged passages cost no AI request
        if doc:
            reuse = {c.content: c.embedding for c in doc.chunks if c.embedding is not None}
            db.delete(doc)
            db.flush()
        passages = split_pages(_pages(path, src.get("tables", False)))
        kept = [p for p in passages if not any(re.search(rx, p.text, re.IGNORECASE) for rx in exclude)]
        left_out, passages = len(passages) - len(kept), kept
        vectors: list[list[float] | None] = [reuse.get(p.text) for p in passages] if embed else [None] * len(passages)
        missing = [i for i, v in enumerate(vectors) if v is None]
        if embed and missing:
            for i, v in zip(missing, _embed(provider, [passages[i].text for i in missing], pacer), strict=True):
                vectors[i] = v
        doc = KnowledgeDocument(
            file=src["file"], title=src["title"], publisher=src["publisher"],
            published=date.fromisoformat(src["published"]), url=src["url"], sha256=sha,
        )
        doc.chunks = [
            KnowledgeChunk(ord=i, page=p.page, content=p.text, embedding=v) for i, (p, v) in enumerate(zip(passages, vectors, strict=True))
        ]
        db.add(doc)
        db.commit()  # keep finished documents if a later one fails (e.g. the AI quota runs out)
        report.append(
            f"{src['file']}: {len(passages)} passages"
            + (f" ({left_out} left out: {src.get('exclude_reason', 'excluded')})" if left_out else "")
            + ("" if embed else " (no embeddings: keyword search only)")
        )
    gone = db.execute(delete(KnowledgeDocument).where(KnowledgeDocument.file.not_in([s["file"] for s in sources]))).rowcount
    if gone:
        report.append(f"removed {gone} document(s) no longer in sources.json")
    db.commit()
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    provider = None if "--no-embed" in sys.argv else get_provider()
    if provider is None and "--no-embed" not in sys.argv:
        print("No AI provider configured (GEMINI_API_KEY / LLM_PROVIDER): storing passages for keyword search only.")
    with new_session() as db:
        for line in ingest(db, provider):
            print(line)
        db.commit()


if __name__ == "__main__":
    main()
