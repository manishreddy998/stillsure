"""A small memory agent to test against.

It is not meant to be a good agent. It is meant to fail the way real memory agents fail, in a way we can measure.

Writer   every user sentence becomes a note. The `scd` policy also closes older notes that look like the same fact.
Retriever BM25 over the notes that are indexed, and open for `scd`.
Reader   extractive. It answers with the note it picked, and hedges when the match is weak.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .values import STOPWORDS, content_words, tokens

POLICIES = ("append", "recent", "scd")
SURE = 'You told me about this before. "{text}"'
HEDGED = 'I think it might be this one, but I am not sure. "{text}"'
ABSTAIN = "I don't have anything about that in my notes."


@dataclass
class Note:
    id: int
    text: str
    session: int
    open: bool = True
    closed: int | None = None
    indexed: bool = True
    source: tuple[str, int] | None = None
    carries_value: bool = True


def _index_terms(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in STOPWORDS]


def compress(text: str, aliases: tuple[str, ...]) -> str:
    """A lossy summary of a sentence that keeps the topic and loses the value."""
    out = text
    for alias in sorted(aliases, key=len, reverse=True):
        out = re.sub(r"(?<![\w$])" + re.escape(alias) + r"(?!\w)", "", out, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", out).strip()


class BM25:
    def __init__(self, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.postings: dict[str, dict[int, int]] = defaultdict(dict)
        self.length: dict[int, int] = {}
        self.terms: dict[int, list[str]] = {}
        self.total = 0

    def add(self, doc_id: int, text: str) -> None:
        terms = Counter(_index_terms(text))
        for term, tf in terms.items():
            self.postings[term][doc_id] = tf
        self.length[doc_id] = sum(terms.values())
        self.terms[doc_id] = list(terms)
        self.total += self.length[doc_id]

    def remove(self, doc_id: int) -> None:
        if doc_id not in self.length:
            return
        for term in self.terms.pop(doc_id):
            self.postings[term].pop(doc_id, None)
        self.total -= self.length.pop(doc_id)

    def search(self, query: str, k: int) -> list[tuple[int, float]]:
        n = len(self.length)
        if n == 0:
            return []
        avg = self.total / n
        scores: dict[int, float] = defaultdict(float)
        for term in set(_index_terms(query)):
            docs = self.postings.get(term)
            if not docs:
                continue
            idf = math.log(1 + (n - len(docs) + 0.5) / (len(docs) + 0.5))
            for doc_id, tf in docs.items():
                norm = tf + self.k1 * (1 - self.b + self.b * self.length[doc_id] / avg)
                scores[doc_id] += idf * tf * (self.k1 + 1) / norm
        return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:k]


class MemoryAgent:
    def __init__(
        self,
        policy: str = "append",
        top_k: int = 3,
        sure_score: float = 7.0,
        min_score: float = 2.0,
        close_overlap: int = 3,
        close_jaccard: float = 0.2,
        reader=None,
    ):
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        self.policy = policy
        self.top_k = top_k
        self.sure_score = sure_score
        self.min_score = min_score
        self.close_overlap = close_overlap
        self.close_jaccard = close_jaccard
        self.reader = reader
        self.notes: list[Note] = []
        self.index = BM25()
        self._words: dict[int, set[str]] = {}

    def write(self, session: int, text: str, source=None, fault: str | None = None, aliases=()) -> list[dict]:
        """Store a user sentence. Returns the trace events it caused."""
        if fault == "write_drop":
            return []
        carries = True
        if fault == "write_compress":
            text = compress(text, aliases)
            carries = False
        note = Note(len(self.notes), text, session, source=source, carries_value=carries)
        note.indexed = fault != "retrieval_unindexed"
        events = []
        words = content_words(text)
        if self.policy == "scd":
            for other in self.notes:
                if not other.open:
                    continue
                shared = len(words & self._words[other.id])
                union = len(words | self._words[other.id]) or 1
                if shared >= self.close_overlap and shared / union >= self.close_jaccard:
                    other.open = False
                    other.closed = session
                    self.index.remove(other.id)
                    events.append({"type": "note_closed", "session": session, "note_id": other.id})
        self.notes.append(note)
        self._words[note.id] = words
        if note.indexed:
            self.index.add(note.id, text)
        events.insert(0, {"type": "note_written", "session": session, "note_id": note.id, "text": text})
        return events

    def retrieve(self, question: str) -> list[tuple[Note, float]]:
        return [(self.notes[i], s) for i, s in self.index.search(question, self.top_k)]

    def answer(self, question: str, prefer_oldest: bool = False) -> tuple[str, Note | None, list[tuple[Note, float]]]:
        hits = self.retrieve(question)
        if self.reader is not None:
            return self.reader.answer(question, hits), None, hits
        if not hits or hits[0][1] < self.min_score:
            return ABSTAIN, None, hits
        if prefer_oldest:
            note, score = min(hits, key=lambda h: (h[0].session, h[0].id))
        elif self.policy == "recent":
            top = hits[0][1]
            near = [h for h in hits if h[1] >= 0.6 * top]
            note, score = max(near, key=lambda h: (h[0].session, h[0].id))
        else:
            note, score = hits[0]
        template = SURE if score >= self.sure_score else HEDGED
        return template.format(text=note.text), note, hits
