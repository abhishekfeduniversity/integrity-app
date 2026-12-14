"""Passage-level text overlap detection between a submission and supplied documents.

Word shingles seed candidate matches which are then extended greedily and merged across small gaps
(to tolerate light editing). Only the documents supplied to the case are compared; this is not an
internet-wide or database-wide plagiarism check.
"""

import re
from dataclasses import dataclass

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")
SHINGLE = 6
MIN_MATCH_TOKENS = 10
MAX_GAP = 4
CITATION_NEAR_RE = re.compile(
    r"\(([A-Z][A-Za-z\-’']+[^()]{0,60}?,\s*(?:\d{4}|n\.d\.)[a-z]?[^()]{0,30})\)|\[\d+(?:[,\-–]\s*\d+)*\]"
)
QUOTE_CHARS = "\"“”‘’'"


@dataclass
class Token:
    norm: str
    start: int
    end: int


@dataclass
class Match:
    sub_start: int  # token index (inclusive)
    sub_end: int  # token index (exclusive)
    src_start: int
    src_end: int


@dataclass
class Passage:
    submission_excerpt: str
    source_excerpt: str
    sub_char_start: int
    sub_char_end: int
    src_char_start: int
    src_char_end: int
    token_length: int
    exact_ratio: float
    quoted: bool
    citation_nearby: str | None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class OverlapResult:
    passages: list[Passage]
    matched_tokens: int
    submission_tokens: int
    source_tokens: int

    @property
    def coverage(self) -> float:
        return self.matched_tokens / self.submission_tokens if self.submission_tokens else 0.0


def tokens(text: str) -> list[Token]:
    return [Token(m.group(0).lower().replace("’", "'"), m.start(), m.end()) for m in WORD_RE.finditer(text)]


def _seed_matches(sub: list[Token], src: list[Token]) -> list[Match]:
    index: dict[tuple, list[int]] = {}
    for i in range(len(src) - SHINGLE + 1):
        index.setdefault(tuple(t.norm for t in src[i:i + SHINGLE]), []).append(i)
    matches: list[Match] = []
    i = 0
    while i <= len(sub) - SHINGLE:
        key = tuple(t.norm for t in sub[i:i + SHINGLE])
        best: Match | None = None
        for j in index.get(key, [])[:20]:
            a, b = i + SHINGLE, j + SHINGLE
            while a < len(sub) and b < len(src) and sub[a].norm == src[b].norm:
                a, b = a + 1, b + 1
            if not best or a - i > best.sub_end - best.sub_start:
                best = Match(i, a, j, b)
        if best:
            matches.append(best)
            i = best.sub_end
        else:
            i += 1
    return matches


def _merge(matches: list[Match]) -> list[tuple[Match, int]]:
    """Merge neighbouring matches separated by small edits. Returns (match, exact_token_count)."""
    merged: list[tuple[Match, int]] = []
    for m in sorted(matches, key=lambda x: x.sub_start):
        exact = m.sub_end - m.sub_start
        if merged:
            prev, prev_exact = merged[-1]
            if 0 <= m.sub_start - prev.sub_end <= MAX_GAP and 0 <= m.src_start - prev.src_end <= MAX_GAP:
                merged[-1] = (Match(prev.sub_start, m.sub_end, prev.src_start, m.src_end), prev_exact + exact)
                continue
        merged.append((m, exact))
    return merged


def _is_quoted(text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 3):start]
    after = text[end:end + 3]
    return any(q in before for q in QUOTE_CHARS) and any(q in after for q in QUOTE_CHARS)


def _citation_nearby(text: str, start: int, end: int) -> str | None:
    window = text[max(0, start - 120):min(len(text), end + 160)]
    m = CITATION_NEAR_RE.search(window)
    return m.group(0) if m else None


def compare(submission: str, source: str) -> OverlapResult:
    sub, src = tokens(submission), tokens(source)
    if len(sub) < SHINGLE or len(src) < SHINGLE:
        return OverlapResult([], 0, len(sub), len(src))
    passages: list[Passage] = []
    matched = 0
    for m, exact in _merge(_seed_matches(sub, src)):
        length = m.sub_end - m.sub_start
        if length < MIN_MATCH_TOKENS:
            continue
        matched += length
        s0, s1 = sub[m.sub_start].start, sub[m.sub_end - 1].end
        r0, r1 = src[m.src_start].start, src[m.src_end - 1].end
        passages.append(
            Passage(
                submission_excerpt=submission[s0:s1],
                source_excerpt=source[r0:r1],
                sub_char_start=s0,
                sub_char_end=s1,
                src_char_start=r0,
                src_char_end=r1,
                token_length=length,
                exact_ratio=round(exact / length, 3),
                quoted=_is_quoted(submission, s0, s1),
                citation_nearby=_citation_nearby(submission, s0, s1),
            )
        )
    return OverlapResult(passages, matched, len(sub), len(src))
