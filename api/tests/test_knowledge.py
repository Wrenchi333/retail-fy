"""GST document search (RAG): chunking, ingestion, hybrid retrieval, the assistant tool and the evaluation."""

import hashlib
import json
import re
from types import SimpleNamespace

import numpy as np
import pytest
from google.genai import errors
from sqlalchemy import func, select

from app.chat import tools
from app.knowledge import ingest as ingest_mod
from app.knowledge import search as search_mod
from app.knowledge.chunking import MAX_CHARS, split_pages
from app.knowledge.evaluate import evaluate, rank_of
from app.knowledge.ingest import Pacer, ingest
from app.knowledge.search import rrf, search
from app.llm.base import LLMError
from app.llm.gemini import GeminiProvider
from app.models import KnowledgeChunk, KnowledgeDocument


class WordVectors:
    """Offline stand-in for the embedding model: a unit vector of hashed words, so shared words = similar meaning."""

    name = "fake"

    def __init__(self):
        self.calls = 0

    def embed(self, texts, task):
        self.calls += 1
        out = []
        for t in texts:
            v = np.zeros(64)
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
            out.append((v / (np.linalg.norm(v) or 1)).tolist())
        return out


DOC_A = [
    "9/9/25, 12:53 PM Press Release:Press Information Bureau\n"
    "1. When will the changes in GST rates come into force? The new rates are effective from 22nd September, 2025 for "
    "most goods and services, while cigarettes, chewing tobacco and beedi keep their existing rates and compensation "
    "cess until the loans taken to pay compensation to States are fully repaid.\n"
    "https://www.pib.gov.in/PressReleasePage.aspx?PRID=1 1/2",
    "2. What is the new GST rate on toilet soap bar? The new GST rate on toilet soap bar is 5%. Liquid soap stays at "
    "18% because it is used mostly by richer households, so the cut targets everyday hygiene items that almost every "
    "family buys every month, such as soap bars, hair oil, toothpaste and toothbrushes.",
]
DOC_B = [
    "9.4.4 Composition Scheme: 9.4.4.1 Under the scheme, a person with annual turnover up to Rs. 1.5 crore needs to pay "
    "tax at 1% of turnover and cannot claim input tax credit or make inter-state supplies of goods.",
]


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A knowledge folder with two 'PDFs' whose page text is supplied directly (no PDF parsing in tests)."""
    pages = {"a.pdf": DOC_A, "b.pdf": DOC_B}
    for name in pages:
        (tmp_path / name).write_bytes(name.encode())
    sources = [
        {"file": "a.pdf", "title": "GST 2.0 FAQs", "publisher": "GST Council", "published": "2025-09-03", "url": "https://example.gov.in/a.pdf"},
        {"file": "b.pdf", "title": "GST Concept & Status", "publisher": "CBIC", "published": "2019-04-01", "url": "https://example.gov.in/b.pdf"},
    ]
    (tmp_path / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
    monkeypatch.setattr(ingest_mod, "_pages", lambda path, tables=False: pages[path.name])
    return tmp_path


def no_wait_pacer():
    return Pacer(limit=1000, sleep=lambda s: None)


@pytest.fixture(autouse=True)
def _no_threshold(monkeypatch):
    """The word-hash vectors score lower than real embeddings; tests that need the threshold set it themselves."""
    monkeypatch.setattr(search_mod, "MIN_SIMILARITY", 0.0)


# ---- chunking -----------------------------------------------------------------------------------------------------

def test_split_cleans_print_noise_and_splits_at_questions():
    passages = split_pages(DOC_A)
    text = " ".join(p.text for p in passages)
    assert "Press Release:Press Information Bureau" not in text and "https://" not in text
    assert [p.text[:3] for p in passages] == ["1. ", "2. "]
    assert [p.page for p in passages] == [1, 2]


def test_long_sections_are_cut_with_their_heading_repeated():
    long = "9.4.11 Return: " + " ".join(f"Sentence number {i} about returns and filing." for i in range(80))
    passages = split_pages([long])
    assert len(passages) > 1 and all(len(p.text) <= MAX_CHARS for p in passages)
    assert all(p.text.startswith("9.4.11 Return:") for p in passages[1:])


def test_short_blocks_are_joined_and_table_rows_dont_split():
    passages = split_pages(["3. Which notification? Notification 9/2025.\n4. Is ITC available? Yes, as per section 16.",
                            "5. COAL (5% to 18%)\n1. 2701 Coal; briquettes\n2. 2702 Lignite"])
    assert len(passages) == 1  # all short: joined into one passage
    assert "2701 Coal" in passages[0].text and "2702 Lignite" in passages[0].text


# ---- ingestion ----------------------------------------------------------------------------------------------------

def test_ingest_stores_passages_with_embeddings_and_skips_unchanged_files(db, library):
    provider = WordVectors()
    report = ingest(db, provider, library, no_wait_pacer())
    assert report == ["a.pdf: 2 passages", "b.pdf: 1 passages"]
    chunks = db.scalars(select(KnowledgeChunk).order_by(KnowledgeChunk.ord)).all()
    assert len(chunks) == 3 and all(len(c.embedding) == 64 for c in chunks)
    assert db.scalar(select(KnowledgeDocument.published).where(KnowledgeDocument.file == "b.pdf")).isoformat() == "2019-04-01"

    calls = provider.calls
    assert ingest(db, provider, library, no_wait_pacer()) == ["a.pdf: unchanged, skipped", "b.pdf: unchanged, skipped"]
    assert provider.calls == calls  # nothing re-embedded


def test_changed_and_removed_documents_are_replaced_and_deleted(db, library):
    ingest(db, WordVectors(), library, no_wait_pacer())
    (library / "a.pdf").write_bytes(b"new edition")
    sources = json.loads((library / "sources.json").read_text(encoding="utf-8"))[:1]
    (library / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
    report = ingest(db, WordVectors(), library, no_wait_pacer())
    assert report == ["a.pdf: 2 passages", "removed 1 document(s) no longer in sources.json"]
    assert db.scalars(select(KnowledgeDocument.file)).all() == ["a.pdf"]


def test_without_ai_passages_are_stored_for_keyword_search_and_embedded_later(db, library):
    report = ingest(db, None, library, no_wait_pacer())
    assert report[0] == "a.pdf: 2 passages (no embeddings: keyword search only)"
    assert db.scalar(select(func.count()).where(KnowledgeChunk.embedding.is_not(None))) == 0
    assert search(db, "toilet soap", None)[0].text.startswith("2. What is the new GST rate on toilet soap")

    ingest(db, WordVectors(), library, no_wait_pacer())  # AI now configured: incomplete documents are redone
    assert db.scalar(select(func.count()).where(KnowledgeChunk.embedding.is_(None))) == 0


def test_pacer_waits_out_the_rest_of_the_minute():
    now, slept = [0.0], []
    pacer = Pacer(limit=90, window=61, sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
    pacer.take(80)
    now[0] = 20.0
    pacer.take(80)  # 160 in a minute would break the limit: wait the remaining 41 s
    assert slept == [41.0]
    pacer.take(5)
    assert slept == [41.0]  # 85 in the new window: fine


# ---- retrieval ----------------------------------------------------------------------------------------------------

def test_rrf_rewards_passages_found_by_both_methods():
    a, b, c = "a", "b", "c"
    scores = rrf([[a, b], [b, c]])
    assert max(scores, key=scores.get) == b  # 2nd + 1st beats either single first place
    assert scores[a] == pytest.approx(1 / 61) and scores[b] == pytest.approx(1 / 62 + 1 / 61)


def test_search_returns_cited_passages(db, library):
    ingest(db, WordVectors(), library, no_wait_pacer())
    hits = search(db, "composition scheme turnover limit", WordVectors(), limit=2)  # the fake embedding counts shared words
    assert hits[0].file == "b.pdf" and "1.5 crore" in hits[0].text
    assert (hits[0].title, hits[0].publisher, hits[0].published.isoformat(), hits[0].page) == ("GST Concept & Status", "CBIC", "2019-04-01", 1)
    hybrid = search(db, "composition scheme turnover", WordVectors(), limit=2, method="hybrid")
    assert hybrid[0].file == "b.pdf"


def test_search_falls_back_to_keywords_when_embeddings_fail(db, library):
    ingest(db, WordVectors(), library, no_wait_pacer())

    class Down(WordVectors):
        def embed(self, texts, task):
            raise LLMError("quota")

    hits = search(db, "soap bar rate", Down())
    assert hits and "toilet soap bar is 5%" in hits[0].text


def test_uncovered_questions_return_nothing_instead_of_weak_keyword_matches(db, library, monkeypatch):
    ingest(db, WordVectors(), library, no_wait_pacer())
    monkeypatch.setattr(search_mod, "MIN_SIMILARITY", 0.99)  # nothing is this close
    assert search(db, "toilet soap rate", WordVectors()) == []  # not a keyword fallback: the documents don't cover it


def test_documents_without_embeddings_are_searched_by_keyword(db, library):
    ingest(db, None, library, no_wait_pacer())
    provider = WordVectors()
    hits = search(db, "toilet soap", provider)
    assert hits and "toilet soap bar is 5%" in hits[0].text and provider.calls == 0  # no AI request wasted


def test_search_with_no_documents_or_empty_query(db):
    assert search(db, "anything", WordVectors()) == []
    assert search(db, "   ", WordVectors()) == []


# ---- the assistant tool -------------------------------------------------------------------------------------------

def test_tool_returns_passages_with_sources(db, library, monkeypatch):
    ingest(db, WordVectors(), library, no_wait_pacer())
    monkeypatch.setattr(tools, "get_provider", WordVectors)
    out = tools.execute(db, None, "search_gst_documents", {"query": "toilet soap rate"})
    first = out["passages"][0]
    assert first["source"] == "GST 2.0 FAQs, GST Council, 03 Sep 2025, page 2"
    assert first["url"] == "https://example.gov.in/a.pdf" and "5%" in first["text"]
    assert tools.execute(db, None, "search_gst_documents", {"query": ""}) == {"error": "query is required (the GST question, in English)"}


def test_tool_says_when_nothing_is_found(db, monkeypatch):
    monkeypatch.setattr(tools, "get_provider", WordVectors)
    out = tools.execute(db, None, "search_gst_documents", {"query": "lottery tickets"})
    assert out["passages"] == [] and "Nothing about this" in out["note"]


# ---- evaluation ---------------------------------------------------------------------------------------------------

def test_evaluation_scores_each_method(db, library):
    ingest(db, WordVectors(), library, no_wait_pacer())
    questions = [
        {"question": "When do the new GST rates start?", "file": "a.pdf", "phrase": "22nd September, 2025"},
        {"question": "composition scheme turnover limit", "file": "b.pdf", "phrase": "Rs. 1.5 crore"},
    ]
    provider = WordVectors()
    results = {s.method: s for s in evaluate(db, provider, questions)}
    assert provider.calls == 1  # every question embedded in one request
    assert set(results) == {"keyword", "meaning", "hybrid"}
    assert results["hybrid"].hit5 == 100.0 and results["hybrid"].misses == []
    assert rank_of(search(db, "toilet soap", None), "a.pdf", "TOILET  soap bar") == 1  # case and spacing ignored
    assert rank_of(search(db, "toilet soap", None), "x.pdf", "nothing", [{"file": "a.pdf", "phrase": "soap bar"}]) == 1


# ---- Gemini embeddings: the per-minute free-tier limit -----------------------------------------------------------

def _rate_limited():
    return errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                             "message": "Embed content requests per minute limit exceeded. Please retry in 0.5s."}})


def test_document_embedding_waits_and_retries_on_the_per_minute_limit(monkeypatch):
    replies = [_rate_limited(), SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0])])]

    def embed_content(**kw):
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    slept = []
    monkeypatch.setattr("app.llm.gemini.time.sleep", slept.append)
    provider = GeminiProvider("key", "m", client=SimpleNamespace(models=SimpleNamespace(embed_content=embed_content)))
    assert provider.embed(["passage"], "document") == [pytest.approx([0.6, 0.8])]  # unit length
    assert slept == [1.5]  # the suggested 0.5 s, plus a second of margin


def test_query_embedding_does_not_wait(monkeypatch):
    def embed_content(**kw):
        raise _rate_limited()

    monkeypatch.setattr("app.llm.gemini.time.sleep", lambda s: pytest.fail("a chat question must not wait"))
    provider = GeminiProvider("key", "m", client=SimpleNamespace(models=SimpleNamespace(embed_content=embed_content)))
    with pytest.raises(LLMError):
        provider.embed(["question"], "query")


# ---- per-document settings: exclusions and table layouts --------------------------------------------------------

def test_exclusions_reprocess_the_document_and_reuse_unchanged_embeddings(db, library):
    provider = WordVectors()
    ingest(db, provider, library, no_wait_pacer())
    sources = json.loads((library / "sources.json").read_text(encoding="utf-8"))
    sources[0]["exclude"], sources[0]["exclude_reason"] = ["toilet soap"], "superseded"
    (library / "sources.json").write_text(json.dumps(sources), encoding="utf-8")

    calls = provider.calls
    report = ingest(db, provider, library, no_wait_pacer())
    assert report == ["a.pdf: 1 passages (1 left out: superseded)", "b.pdf: unchanged, skipped"]
    assert provider.calls == calls  # the remaining passage kept its stored embedding: no AI request
    assert not any("toilet soap" in c for c in db.scalars(select(KnowledgeChunk.content)))


def test_table_pages_are_read_row_by_row():
    class Table:
        bbox = (0, 100, 600, 800)

        def extract(self):
            return [["S. No.", "Question", "Answer"], ["1.", "How can I\nregister?", "Online on the\nGST portal."], [None, None, None]]

    class Page:
        def find_tables(self):
            return [Table()]

        def outside_bbox(self, bbox):
            return SimpleNamespace(extract_text=lambda: "FAQ on GST registration")

        def extract_text(self):
            return "1. How can I You can register? apply online"  # what reading straight across gives

    assert ingest_mod._page_text(Page(), tables=True) == "FAQ on GST registration\n1. How can I register? Online on the GST portal."
    assert ingest_mod._page_text(Page(), tables=False) == "1. How can I You can register? apply online"


def test_nul_characters_and_pib_footers_are_removed():
    page = "1. Isabgol seeds will attract NIL rate of GST from now on, irrespective of form, as recommended.\n" * 4
    page += "(Release ID: 2320934)Visitor Counter : 21879 Read this release in: Kannada , \x00Hindi\n"
    text = " ".join(p.text for p in split_pages([page]))
    assert "\x00" not in text and "Visitor Counter" not in text and "Isabgol" in text
