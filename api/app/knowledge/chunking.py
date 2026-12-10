"""Split document pages into passages for retrieval.

Pages are cleaned of browser print headers and footers, split where a numbered question or section starts
("1. When will…", "Q 12.", "9.4.4 Composition Scheme:"), then packed into passages of at most MAX_CHARS.
So a passage is usually one question with its answer, or one numbered section. A section that is too long is
cut at sentence ends, and each later piece starts with the section's first line so it still makes sense alone.
"""

import re
from dataclasses import dataclass

MAX_CHARS = 1200
MIN_CHARS = 250  # shorter blocks are joined to the next one

NOISE = [
    re.compile(r"^\d{1,2}/\d{1,2}/\d{2}, \d{1,2}:\d{2} [AP]M\b.*$"),  # "9/9/25, 12:53 PM Press Release:…" (print header)
    re.compile(r"^https?://\S+(\s+\d+/\d+)?$"),  # "https://www.pib.gov.in/… 5/10" (print footer)
    re.compile(r"^\d+\s*\|\s*\d+$"),  # "21 | 54" (page number)
    re.compile(r"^(\(Release ID: \d+\)|Visitor Counter|Read this release in:).*$"),  # PIB page footer
]
# A question or numbered heading: "Q 3.", "Q.3", "12. What…", "9.4.4 Composition Scheme:" (a capital letter after the
# number keeps rate-table rows like "6. 1522 Degras…" from splitting).
START = re.compile(r"^(?:Q\.?\s*\d+[.:]?\s|\d{1,3}(?:\.\d{1,3})*\.?\s+[A-Z(])")
SENTENCE_END = re.compile(r"(?<=[.?!;:])\s+")


@dataclass
class Passage:
    page: int  # 1-based page where the passage starts
    text: str


def _lines(pages: list[str]) -> list[tuple[int, str]]:
    out = []
    for number, page in enumerate(pages, start=1):
        for raw in page.splitlines():
            line = " ".join(raw.replace("\x00", "").split())  # some PDFs hide NUL characters; Postgres rejects them
            if line and not any(p.match(line) for p in NOISE):
                out.append((number, line))
    return out


def _blocks(lines: list[tuple[int, str]]) -> list[tuple[int, list[str]]]:
    blocks: list[tuple[int, list[str]]] = []
    for page, line in lines:
        if not blocks or START.match(line):
            blocks.append((page, [line]))
        else:
            blocks[-1][1].append(line)
    return blocks


def _split_long(page: int, text: str, heading: str) -> list[Passage]:
    out: list[Passage] = []
    current = ""
    for sentence in SENTENCE_END.split(text):
        if current and len(current) + 1 + len(sentence) > MAX_CHARS:
            out.append(Passage(page, current))
            current = f"{heading[:150]} (continued) {sentence}"
        else:
            current = f"{current} {sentence}".strip()
        while len(current) > MAX_CHARS:  # one "sentence" longer than a passage (e.g. a table): hard cut
            out.append(Passage(page, current[:MAX_CHARS]))
            current = f"{heading[:150]} (continued) {current[MAX_CHARS:]}"
    if current:
        out.append(Passage(page, current))
    return out


def split_pages(pages: list[str]) -> list[Passage]:
    passages: list[Passage] = []
    pending: tuple[int, str] | None = None  # a short block waiting to be joined to the next
    for page, lines in _blocks(_lines(pages)):
        text = " ".join(lines)
        if pending:
            page, text = pending[0], f"{pending[1]} {text}"
            pending = None
        if len(text) < MIN_CHARS:
            pending = (page, text)
            continue
        passages.extend(_split_long(page, text, lines[0]))
    if pending:
        passages.append(Passage(*pending))
    return passages
