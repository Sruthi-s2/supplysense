"""Retrieval over the SupplySense help pages (knowledge/*.md) with BM25.

The help pages are small, so a keyword ranking is enough and needs no vector database or embedding model:
each paragraph is one passage, scored with BM25 (the ranking used by classic search engines).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"
STOP_WORDS = set("a an and are as at be by can do does for from how i if in is it its my of on or the this to "
                 "what when where which who why with you your we our me".split())


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    # A light stemmer: "invoices" and "invoice" are the same word for search.
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in words if w not in STOP_WORDS]


@dataclass(frozen=True)
class Passage:
    title: str   # the page heading
    source: str  # the file name
    text: str


class HelpIndex:
    K1, B = 1.5, 0.75

    def __init__(self, directory: Path = KNOWLEDGE_DIR):
        self.passages: list[Passage] = []
        for path in sorted(directory.glob("*.md")):
            content = path.read_text(encoding="utf-8")
            title = next((line.lstrip("# ").strip() for line in content.splitlines() if line.startswith("#")), path.stem)
            for block in re.split(r"\n\s*\n", content):
                block = " ".join(line.strip() for line in block.splitlines() if not line.startswith("#")).strip()
                if block:
                    self.passages.append(Passage(title, path.name, block))
        # The title is part of each passage, so "disputes" finds the disputes page.
        self.docs = [tokens(p.title + " " + p.text) for p in self.passages]
        self.lengths = [len(d) for d in self.docs]
        self.average = sum(self.lengths) / max(len(self.lengths), 1)
        self.counts = [Counter(d) for d in self.docs]
        frequency = Counter(word for d in self.docs for word in set(d))
        n = len(self.docs)
        self.idf = {word: math.log(1 + (n - df + 0.5) / (df + 0.5)) for word, df in frequency.items()}

    def search(self, query: str, limit: int = 3) -> list[Passage]:
        words = tokens(query)
        scored = []
        for i, counts in enumerate(self.counts):
            score = 0.0
            for word in words:
                tf = counts.get(word, 0)
                if tf:
                    norm = tf + self.K1 * (1 - self.B + self.B * self.lengths[i] / self.average)
                    score += self.idf[word] * tf * (self.K1 + 1) / norm
            if score > 0:
                scored.append((score, i))
        scored.sort(reverse=True)
        return [self.passages[i] for _, i in scored[:limit]]
