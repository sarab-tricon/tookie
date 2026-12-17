"""Keyword search (BM25) over doc sections. Pure Python, no server, no embeddings, nothing leaves the machine."""

from __future__ import annotations

import math
import re
from collections import Counter

from .store import Section, load_sections

K1, B = 1.5, 0.75
MIN_SCORE = 5.5  # below this the docs are treated as not covering the question
MIN_COVERAGE = 0.5  # share of the question's (weighted) words the section must contain...
STRONG_SCORE = 9.0  # ...unless it matches strongly anyway
SCOPE_TERMS = frozenset({"bridge", "dscr"})  # a question about one product is not answered from another's section
HEADING_BOOST = 3  # heading words count extra

STOPWORDS = frozenset(
    """a an the is are was were be been of to in on for and or not no do does did how what when where who which why
    can could should would will i we you it its this that these those with as at by from if then than there their
    our my me about any all use used using get got give tell please need want show many much have has had also""".split()
)


def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)  # liquidityShortage -> liquidity Shortage
    out = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in STOPWORDS or len(word) < 2:
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                word = word[: -len(suffix)]
                break
        if word.endswith("e") and len(word) > 4:  # score / scores -> scor
            word = word[:-1]
        elif word.endswith("y") and len(word) > 4:  # property / properties -> properti
            word = word[:-1] + "i"
        out.append(word)
    return out


class Index:
    def __init__(self, sections: tuple[Section, ...]) -> None:
        self.sections = sections
        self.docs = [Counter(tokens(s.text) + tokens(s.section) * HEADING_BOOST + tokens(s.doc)) for s in sections]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg_len = sum(self.lengths) / max(len(self.lengths), 1)
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, question: str, k: int = 3) -> list[tuple[float, float, Section]]:
        q = set(tokens(question))
        unseen = max(self.idf.values())  # a query word no doc contains counts as a full miss
        total_weight = sum(self.idf.get(t, unseen) for t in q) or 1.0
        scored = []
        for i, d in enumerate(self.docs):
            hits = [t for t in q if t in d]
            if not hits:
                continue
            coverage = sum(self.idf[t] for t in hits) / total_weight
            score = 0.0
            for t in hits:
                tf = d[t]
                score += self.idf[t] * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lengths[i] / self.avg_len))
            scored.append((score, coverage, self.sections[i]))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:k]


_index: Index | None = None


def retrieve(question: str, k: int = 3) -> list[tuple[float, Section]]:
    """Top sections for the question, best first; sections that do not clearly cover it are dropped."""
    global _index
    if _index is None:
        _index = Index(load_sections())
    scope = set(re.findall(r"[a-z]+", question.lower())) & SCOPE_TERMS
    out = []
    for score, coverage, sec in _index.search(question, k * 3):
        if score < MIN_SCORE or (coverage < MIN_COVERAGE and score < STRONG_SCORE):
            continue
        haystack = f"{sec.doc} {sec.section} {sec.text}".lower()
        if any(term not in haystack for term in scope):
            continue
        out.append((score, sec))
    return out[:k]
