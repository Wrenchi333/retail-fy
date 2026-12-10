"""Search over the GST documents: meaning (embedding) similarity, with keyword ranking as the fallback.

meaning  cosine similarity between the question's embedding and every passage's embedding (exact search in numpy).
         Finds passages that say the same thing in other words ("bathing soap bars" → "toilet soap bar … 5%").
keyword  Postgres full-text search (stemmed English words, ts_rank_cd). Used when embeddings are unavailable (no AI
         key, rate limit, service down), so the assistant can still cite the documents.
hybrid   reciprocal rank fusion of both lists (each passage scores 1 / (60 + rank) per list). Kept for comparison: on
         the 24-question evaluation (app.knowledge.evaluate) it found the right passage in the top 5 for 83% of
         questions against 92% for meaning alone, and any keyword weight from 0.1 to 1 lowered the score.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.llm.base import LLMError, LLMProvider
from app.models import KnowledgeChunk, KnowledgeDocument

log = logging.getLogger(__name__)
Method = Literal["keyword", "meaning", "hybrid"]
CANDIDATES = 20  # results taken from each list before fusing
RRF_K = 60  # the standard constant from the RRF paper (Cormack et al., 2009)
# Below this cosine similarity a passage isn't about the question. Measured with gemini-embedding-001: all 24 evaluation
# questions score >= 0.647 for their best passage; off-topic questions (loans, UPI, income tax) score 0.51-0.58.
MIN_SIMILARITY = 0.62


@dataclass
class Hit:
    chunk_id: uuid.UUID
    file: str
    title: str
    publisher: str
    published: date
    url: str
    page: int
    text: str
    score: float


def keyword_ranking(db: Session, query: str, limit: int = CANDIDATES) -> list[uuid.UUID]:
    rows = db.execute(
        text("""
            SELECT id FROM knowledge_chunks, websearch_to_tsquery('english', :q) AS q
            WHERE tsv @@ q ORDER BY ts_rank_cd(tsv, q) DESC, ord LIMIT :n
        """),
        {"q": query, "n": limit},
    ).all()
    if rows:
        return [r.id for r in rows]
    # websearch_to_tsquery needs every word to match; retry with any word matching (ranked by how many do).
    rows = db.execute(
        text("""
            SELECT id FROM knowledge_chunks, CAST(replace(CAST(websearch_to_tsquery('english', :q) AS text), '&', '|') AS tsquery) AS q
            WHERE tsv @@ q ORDER BY ts_rank_cd(tsv, q) DESC, ord LIMIT :n
        """),
        {"q": query, "n": limit},
    ).all()
    return [r.id for r in rows]


_cache: dict = {"key": None, "ids": [], "matrix": np.zeros((0, 0), dtype=np.float32)}


def _vectors(db: Session) -> tuple[list[uuid.UUID], np.ndarray]:
    """All passage embeddings as one matrix, re-read from the database only when the passages change."""
    # Re-ingesting replaces a document (new created_at) and removing one changes the count: either refreshes the cache.
    key = tuple(db.execute(
        select(func.count(KnowledgeChunk.id), func.max(KnowledgeDocument.created_at))
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeChunk.embedding.is_not(None))
    ).one())
    if key != _cache["key"]:
        rows = db.execute(select(KnowledgeChunk.id, KnowledgeChunk.embedding).where(KnowledgeChunk.embedding.is_not(None))).all()
        matrix = np.asarray([r.embedding for r in rows], dtype=np.float32) if rows else np.zeros((0, 0), dtype=np.float32)
        _cache.update(key=key, ids=[r.id for r in rows], matrix=matrix)
    return _cache["ids"], _cache["matrix"]


def vector_ranking(db: Session, query_vector: list[float], limit: int = CANDIDATES, min_similarity: float = 0.0) -> list[uuid.UUID]:
    ids, matrix = _vectors(db)
    if not ids:
        return []
    scores = matrix @ np.asarray(query_vector, dtype=np.float32)  # unit-length vectors: dot product = cosine similarity
    return [ids[i] for i in np.argsort(-scores)[:limit] if scores[i] >= min_similarity]


def meaning_ranking(db: Session, provider: LLMProvider, query: str, limit: int = CANDIDATES) -> list[uuid.UUID]:
    if not _vectors(db)[0]:
        raise LLMError("No passages have embeddings yet", retryable=False)  # use keyword search; don't spend an AI request
    return vector_ranking(db, provider.embed([query], "query")[0], limit, MIN_SIMILARITY)


def rrf(rankings: list[list[uuid.UUID]], k: int = RRF_K) -> dict[uuid.UUID, float]:
    scores: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


def search(db: Session, query: str, provider: LLMProvider | None, limit: int = 5, method: Method = "meaning") -> list[Hit]:
    query = " ".join(query.split())[:300]
    if not query:
        return []
    by_meaning: list[uuid.UUID] | None = None  # None = meaning search unavailable; [] = nothing relevant enough
    if method in ("meaning", "hybrid") and provider is not None:
        try:
            by_meaning = meaning_ranking(db, provider, query)
        except LLMError as e:  # no embeddings, service down or over quota: keyword results still answer the question
            log.warning("Meaning search unavailable (%s); using keyword search", e)
    if method == "meaning" and by_meaning is not None:
        rankings = [by_meaning]  # may be empty: the documents don't cover the question
    elif method == "hybrid" and by_meaning is not None:
        rankings = [keyword_ranking(db, query), by_meaning]
    else:
        rankings = [keyword_ranking(db, query)]
    return hits_for(db, rrf(rankings), limit)


def hits_for(db: Session, scores: dict[uuid.UUID, float], limit: int) -> list[Hit]:
    """The `limit` best-scoring passages with their document details, best first."""
    best = sorted(scores, key=scores.__getitem__, reverse=True)[:limit]
    if not best:
        return []
    rows = {
        chunk.id: (chunk, doc)
        for chunk, doc in db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .where(KnowledgeChunk.id.in_(best))
        ).tuples()
    }
    hits = []
    for chunk_id in best:
        chunk, doc = rows[chunk_id]
        hits.append(Hit(chunk_id, doc.file, doc.title, doc.publisher, doc.published, doc.url, chunk.page, chunk.content, round(scores[chunk_id], 5)))
    return hits
