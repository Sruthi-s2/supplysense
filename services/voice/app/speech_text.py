"""Turn an agent's written answer into sentences that sound right when spoken.

Agent answers are written for the screen: Markdown (bold, bullet lists, tables, links), ids and symbols. Read out
literally they sound like "asterisk asterisk Harbor Foods asterisk asterisk". This module removes the formatting,
keeps the words, and splits the text into sentences, so speech can start after the first sentence instead of after
the whole answer (the full answer is still shown on screen).
"""

import re

_RULES = [
    (re.compile(r"```.*?```", re.S), " "),                     # code blocks: not read out
    (re.compile(r"`([^`]*)`"), r"\1"),                          # inline code: keep the text
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),                 # images
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),              # links: keep the link text
    (re.compile(r"https?://\S+"), "the link on screen"),
    (re.compile(r"^\s*\|?\s*:?-{3,}.*$", re.M), " "),           # table separator rows
    (re.compile(r"^[ \t]*\|(.*?)\|?[ \t]*$", re.M), r"\1"),     # table rows: drop the outer pipes
    (re.compile(r"[ \t]*\|[ \t]*"), ", "),                       # table cells -> a list
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),               # headings
    (re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+", re.M), ""),       # bullets and numbered lists
    (re.compile(r"(\*\*|__|\*|_|~~)(?=\S)(.+?)(?<=\S)\1"), r"\2"),  # bold, italic, strikethrough
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile(r"\s*->\s*|\s*→\s*"), " to "),
]
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def clean(text: str) -> str:
    """Written answer -> plain spoken text. Each line becomes its own sentence."""
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split()).strip(" ,")
        if line:
            lines.append(line if line[-1] in ".!?:;" else line + ".")
    return " ".join(lines)


def sentences(text: str, max_chars: int = 600) -> list[str]:
    """Plain text -> sentences, each at most max_chars (a very long one is cut at a comma, else at a space)."""
    out = []
    for sentence in _SENTENCE_END.split(clean(text)):
        while len(sentence) > max_chars:
            cut = sentence.rfind(", ", 0, max_chars)
            cut = cut + 1 if cut > max_chars // 3 else sentence.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            out.append(sentence[:cut].strip(" ,"))
            sentence = sentence[cut:].strip()
        if sentence:
            out.append(sentence)
    return out
