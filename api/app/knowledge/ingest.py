"""Load the official GST documents into the database for the assistant's document search (RAG).

    python -m app.knowledge.ingest            # extract, split, embed and store everything in api/knowledge/
    python -m app.knowledge.ingest --no-embed # store passages only (keyword search works, meaning search doesn't)

api/knowledge/sources.json lists each PDF with its title, publisher, date and source URL. Re-running is safe:
an unchanged file that is already fully stored is skipped, a changed one is replaced, and documents removed from
the list are deleted. Without an AI key, passages are stored without embeddings and search uses keywords only.
"""

import hashlib
import json
import logging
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


def _pages(pdf_path: Path) -> list[str]:
    logging.getLogger("pdfminer").setLevel(logging.ERROR)  # font warnings from government PDFs are harmless
    with pdfplumber.open(pdf_path) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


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
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.file == src["file"]))
        if doc and doc.sha256 == sha and _is_complete(db, doc, embed):
            report.append(f"{src['file']}: unchanged, skipped")
            continue
        if doc:
            db.delete(doc)
            db.flush()
        passages = split_pages(_pages(path))
        vectors = _embed(provider, [p.text for p in passages], pacer) if embed else [None] * len(passages)
        doc = KnowledgeDocument(
            file=src["file"], title=src["title"], publisher=src["publisher"],
            published=date.fromisoformat(src["published"]), url=src["url"], sha256=sha,
        )
        doc.chunks = [
            KnowledgeChunk(ord=i, page=p.page, content=p.text, embedding=v) for i, (p, v) in enumerate(zip(passages, vectors, strict=True))
        ]
        db.add(doc)
        db.commit()  # keep finished documents if a later one fails (e.g. the AI quota runs out)
        report.append(f"{src['file']}: {len(passages)} passages" + ("" if embed else " (no embeddings: keyword search only)"))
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
