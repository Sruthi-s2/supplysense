"""Find company names in what the recogniser heard, by sound and spelling.

Speech recognition is weak at names it has never seen: with her voice, "Harbor Foods" came out as "hardware frauds"
even with the name in Whisper's glossary. Instead of trusting the recogniser for names, every short run of heard words is
compared with this company's partner list:

- by sound: each word is turned into its Metaphone code (an English "sounds like" key: "harbor" and "harbour" both
  become HRBR), and the codes are compared with Jaro-Winkler similarity (0..1, rewards a matching start);
- by spelling: the same similarity on the letters themselves.

The score is the average of the two. "hardware frauds" vs "Harbor Foods" scores about 0.81; unrelated phrases ("overdue
invoices") stay near 0.6. A sure match (>= name_sure) is corrected silently; a likely one (>= name_ask) is corrected
but the session asks the person to confirm it first ("Did you mean Harbor Foods?"). Nothing below name_ask changes.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

import jellyfish

WORD = re.compile(r"[A-Za-z0-9']+")
MIN_SPAN_LETTERS = 4      # never match a name to a tiny word like "the"
MIN_MARGIN = 0.05         # best name must beat the second best by this much, or the person is asked


@dataclass(frozen=True)
class NameMatch:
    heard: str        # the words as recognised, e.g. "hardware frauds"
    name: str         # the partner name, e.g. "Harbor Foods"
    score: float      # 0..1
    sure: bool        # True: corrected without asking; False: ask the person first
    start: int        # character position of `heard` in the original text
    end: int


@dataclass(frozen=True)
class Resolution:
    text: str                       # the text with matched names written correctly
    matches: tuple[NameMatch, ...]

    @property
    def unsure(self) -> tuple[NameMatch, ...]:
        return tuple(m for m in self.matches if not m.sure)


def _key(text: str, joiner: str) -> tuple[str, str]:
    """(sound key, letters), words joined with `joiner`."""
    words = WORD.findall(text)
    return joiner.join(jellyfish.metaphone(w) for w in words), joiner.join(w.lower() for w in words)


def _score(heard: str, name: str, joiner: str) -> float:
    (sound_a, letters_a), (sound_b, letters_b) = _key(heard, joiner), _key(name, joiner)
    by_sound = jellyfish.jaro_winkler_similarity(sound_a, sound_b) if sound_a and sound_b else 0.0
    return (by_sound + jellyfish.jaro_winkler_similarity(letters_a, letters_b)) / 2


def similarity(heard: str, name: str) -> float:
    """Compared word by word and also with the spaces removed ("gift well" = "Giftwell"); the better score counts."""
    if not WORD.search(heard) or not WORD.search(name):
        return 0.0
    if _key(heard, "")[1] == _key(name, "")[1]:
        return 1.0
    return max(_score(heard, name, " "), _score(heard, name, ""))


def resolve(text: str, names: Sequence[str], sure: float = 0.90, ask: float = 0.78) -> Resolution:
    """Correct partner names in `text`. Tries every run of words about as long as each name (one word shorter to one
    longer) and keeps the best non-overlapping matches."""
    words = [(m.group(), m.start(), m.end()) for m in WORD.finditer(text)]
    names = [n for n in dict.fromkeys(" ".join(n.split()) for n in names) if n]
    candidates = []
    for i in range(len(words)):
        for size in range(1, 6):
            span = words[i:i + size]
            if len(span) < size:
                break
            heard = text[span[0][1]:span[-1][2]]
            if sum(len(w) for w, _, _ in span) < MIN_SPAN_LETTERS:
                continue
            scored = sorted(((similarity(heard, n), n) for n in names
                             if abs(len(WORD.findall(n)) - size) <= 1), reverse=True)
            if not scored or scored[0][0] < ask:
                continue
            best, name = scored[0]
            runner_up = scored[1][0] if len(scored) > 1 else 0.0
            is_sure = best >= sure and best - runner_up >= MIN_MARGIN
            candidates.append(NameMatch(heard, name, round(best, 3), is_sure, span[0][1], span[-1][2]))

    chosen: list[NameMatch] = []
    for match in sorted(candidates, key=lambda m: (-m.score, m.start)):
        if all(match.end <= c.start or match.start >= c.end for c in chosen):
            chosen.append(match)
    chosen.sort(key=lambda m: m.start)

    out, last = [], 0
    for match in chosen:
        out.append(text[last:match.start] + match.name)
        last = match.end
    out.append(text[last:])
    return Resolution("".join(out), tuple(chosen))
