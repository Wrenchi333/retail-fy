"""Measure how well the document search finds the right passage, for keyword, meaning and hybrid search.

    python -m app.knowledge.evaluate

api/knowledge/eval_questions.json holds questions a shopkeeper might ask, each with the document and an exact phrase
that the right passage contains, plus optional "also": [{"file", "phrase"}, …] for other passages that answer it
just as well (a press release and its FAQ often both do). Questions are worded differently from the documents on purpose. For each method:
  hit@1  share of questions whose right passage comes first
  hit@5  share whose right passage is in the top 5 (what the assistant reads)
  MRR    mean reciprocal rank: 1 for first place, 1/2 for second, …, 0 if not in the top 10
All questions are embedded in one request, so a run costs a single AI call.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.db import new_session
from app.knowledge.ingest import KNOWLEDGE_DIR
from app.knowledge.search import Hit, hits_for, keyword_ranking, rrf, vector_ranking
from app.llm import get_provider
from app.llm.base import LLMProvider

TOP = 10


@dataclass
class Scores:
    method: str
    hit1: float
    hit5: float
    mrr: float
    misses: list[str]  # questions whose passage wasn't in the top 5


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def rank_of(hits: list[Hit], file: str, phrase: str, also: list[dict] | None = None) -> int | None:
    """1-based rank of the first hit from `file` containing `phrase` (or matching one of `also`), or None."""
    wants = [(file, _norm(phrase))] + [(a["file"], _norm(a["phrase"])) for a in also or []]
    return next((i for i, h in enumerate(hits, start=1) if any(h.file == f and w in _norm(h.text) for f, w in wants)), None)


def evaluate(db: Session, provider: LLMProvider | None, questions: list[dict]) -> list[Scores]:
    vectors = provider.embed([q["question"] for q in questions], "query") if provider else [None] * len(questions)
    runs: dict[str, list[int | None]] = {"keyword": [], "meaning": [], "hybrid": []}
    for q, vector in zip(questions, vectors, strict=True):
        by_keyword = keyword_ranking(db, q["question"], TOP * 2)
        by_meaning = vector_ranking(db, vector, TOP * 2) if vector is not None else []
        for method, rankings in (("keyword", [by_keyword]), ("meaning", [by_meaning]), ("hybrid", [by_keyword, by_meaning])):
            runs[method].append(rank_of(hits_for(db, rrf(rankings), TOP), q["file"], q["phrase"], q.get("also")))
    out = []
    for method, ranks in runs.items():
        if method != "keyword" and provider is None:
            continue
        n = len(ranks)
        out.append(Scores(
            method=method,
            hit1=round(sum(r == 1 for r in ranks) / n * 100, 1),
            hit5=round(sum(r is not None and r <= 5 for r in ranks) / n * 100, 1),
            mrr=round(sum(1 / r for r in ranks if r) / n, 3),
            misses=[q["question"] for q, r in zip(questions, ranks, strict=True) if not (r and r <= 5)],
        ))
    return out


def main() -> None:
    questions = json.loads((KNOWLEDGE_DIR / "eval_questions.json").read_text(encoding="utf-8"))
    with new_session() as db:
        results = evaluate(db, get_provider(), questions)
    print(f"{len(questions)} questions\n{'method':<9} {'hit@1':>7} {'hit@5':>7} {'MRR':>6}")
    for s in results:
        print(f"{s.method:<9} {s.hit1:>6}% {s.hit5:>6}% {s.mrr:>6}")
    for s in results:
        for m in s.misses:
            print(f"  {s.method} missed: {m}")


if __name__ == "__main__":
    main()
