"""Reference-list extraction, citation consistency checks and metadata verification.

A reference that cannot be matched in Crossref is reported as *unverified*, never as fabricated:
many legitimate sources (books, grey literature, web pages) are not indexed there.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

import httpx

from app.config import get_settings

REF_HEADING_RE = re.compile(r"^(?:#+\s*)?(references?|reference list|bibliography|works cited|sources)\s*:?\s*$",
                            re.I | re.M)
YEAR_RE = re.compile(r"\((\d{4}|n\.d\.)[a-z]?(?:,[^)]*)?\)")
ANY_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)])", re.I)
URL_RE = re.compile(r"https?://[^\s)>\]]+")
PAREN_CITE_RE = re.compile(r"\(([^()]*?\b(?:19|20)\d{2}[a-z]?(?:,\s*p{1,2}\.\s*[\d\-–]+)?[^()]*)\)")
NARRATIVE_CITE_RE = re.compile(
    r"\b([A-Z][A-Za-z\-’']+)(?:\s+(?:et al\.|and|&)\s*(?:[A-Z][A-Za-z\-’']+)?)?\s+\(((?:19|20)\d{2})[a-z]?\)"
)
NUMERIC_CITE_RE = re.compile(r"\[(\d+(?:\s*[,\-–]\s*\d+)*)\]")
SURNAME_YEAR_RE = re.compile(r"([A-Z][A-Za-z\-’']+)(?:\s+et al\.)?(?:\s*(?:&|and)\s*[A-Z][A-Za-z\-’']+)?,?\s*((?:19|20)\d{2})")


@dataclass
class Reference:
    index: int
    raw: str
    first_author: str | None
    year: str | None
    title: str | None
    doi: str | None
    url: str | None
    verification: dict = field(default_factory=lambda: {"status": "not_checked"})


@dataclass
class CitationAnalysis:
    references: list[Reference]
    in_text: list[dict]
    style: str
    uncited_references: list[int]
    unmatched_citations: list[dict]
    future_dated: list[int]
    duplicates: list[list[int]]
    has_reference_section: bool


def split_reference_section(text: str) -> tuple[str, str | None]:
    matches = list(REF_HEADING_RE.finditer(text))
    if not matches:
        return text, None
    m = matches[-1]
    return text[:m.start()], text[m.end():].strip()


def _parse_entries(section: str) -> list[str]:
    entries: list[str] = []
    for line in [ln.strip() for ln in section.splitlines()]:
        if not line:
            continue
        starts_new = bool(
            re.match(r"^(\[\d+\]|\d+\.)\s", line)
            or (re.match(r"^[A-Z][A-Za-z\-’']+,\s*(?:[A-Z]\.|[A-Z][a-z]+)", line) and ANY_YEAR_RE.search(line))
            or (re.match(r"^[A-Z][A-Za-z &\-]+\.?\s*\((?:19|20)\d{2}", line))
        )
        if starts_new or not entries:
            entries.append(line)
        else:
            entries[-1] = f"{entries[-1]} {line}"
    return [e for e in entries if len(e) > 15][:60]


def parse_reference(index: int, raw: str) -> Reference:
    body = re.sub(r"^(\[\d+\]|\d+\.)\s*", "", raw)
    year_m = YEAR_RE.search(body) or ANY_YEAR_RE.search(body)
    year = year_m.group(1) if year_m else None
    author_m = re.match(r"^([A-Z][A-Za-z\-’' ]+?)(?:,|\.|\s\()", body)
    title = None
    if year_m and isinstance(year_m.re, re.Pattern) and year_m.re is YEAR_RE:
        after = body[year_m.end():].lstrip(". ")
        title = re.split(r"(?<=[a-z0-9?!])\.\s", after, maxsplit=1)[0].strip() or None
    elif '"' in body or "“" in body:
        q = re.search(r"[\"“]([^\"”]+)[\"”]", body)
        title = q.group(1) if q else None
    doi_m = DOI_RE.search(body)
    url_m = URL_RE.search(body)
    return Reference(
        index=index,
        raw=raw,
        first_author=author_m.group(1).strip() if author_m else None,
        year=year,
        title=title[:300] if title else None,
        doi=doi_m.group(1) if doi_m else None,
        url=url_m.group(0) if url_m else None,
    )


def extract_in_text(body: str) -> tuple[list[dict], str]:
    cites: list[dict] = []
    for m in PAREN_CITE_RE.finditer(body):
        for part in m.group(1).split(";"):
            sm = SURNAME_YEAR_RE.search(part)
            if sm:
                cites.append({"text": part.strip(), "surname": sm.group(1), "year": sm.group(2), "offset": m.start()})
    for m in NARRATIVE_CITE_RE.finditer(body):
        cites.append({"text": m.group(0), "surname": m.group(1), "year": m.group(2), "offset": m.start()})
    numeric = [{"text": m.group(0), "numbers": m.group(1), "offset": m.start()} for m in NUMERIC_CITE_RE.finditer(body)]
    if numeric and len(numeric) > len(cites):
        return numeric, "numeric"
    return cites, ("author-date" if cites else "none")


def _numbers(spec: str) -> set[int]:
    out: set[int] = set()
    for part in re.split(r"\s*,\s*", spec):
        if re.match(r"^\d+\s*[\-–]\s*\d+$", part):
            a, b = [int(x) for x in re.split(r"\s*[\-–]\s*", part)]
            out.update(range(a, min(b, a + 50) + 1))
        elif part.strip().isdigit():
            out.add(int(part))
    return out


def analyse_citations(text: str, reference_year_limit: int | None = None) -> CitationAnalysis:
    body, section = split_reference_section(text)
    references = [parse_reference(i + 1, e) for i, e in enumerate(_parse_entries(section or ""))]
    in_text, style = extract_in_text(body)
    limit = reference_year_limit or date.today().year

    cited_refs: set[int] = set()
    unmatched: list[dict] = []
    if style == "numeric":
        for c in in_text:
            for n in _numbers(c["numbers"]):
                if 1 <= n <= len(references):
                    cited_refs.add(n)
                else:
                    unmatched.append({"text": c["text"], "offset": c["offset"]})
    else:
        for c in in_text:
            hit = [r.index for r in references
                   if r.year and r.year.startswith(c["year"]) and c["surname"].lower() in r.raw[:120].lower()]
            if hit:
                cited_refs.update(hit)
            elif references:
                unmatched.append({"text": c["text"], "offset": c["offset"]})

    future = [r.index for r in references if r.year and r.year.isdigit() and int(r.year) > limit]
    seen: dict[str, list[int]] = {}
    for r in references:
        key = re.sub(r"\W+", "", (r.doi or r.raw).lower())[:80]
        seen.setdefault(key, []).append(r.index)
    return CitationAnalysis(
        references=references,
        in_text=in_text,
        style=style,
        uncited_references=[r.index for r in references if r.index not in cited_refs] if in_text else [],
        unmatched_citations=unmatched[:30],
        future_dated=future,
        duplicates=[v for v in seen.values() if len(v) > 1],
        has_reference_section=section is not None,
    )


def _similarity(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]{3,}", a.lower()))
    tb = set(re.findall(r"[a-z0-9]{3,}", b.lower()))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


class CrossrefVerifier:
    BASE = "https://api.crossref.org/works"

    def __init__(self, client: httpx.Client | None = None):
        s = get_settings()
        agent = "FedUni-Integrity-Assistant/0.1" + (f" (mailto:{s.crossref_mailto})" if s.crossref_mailto else "")
        self.client = client or httpx.Client(timeout=s.http_timeout_seconds, headers={"User-Agent": agent})

    def _get(self, url: str, params: dict | None = None) -> httpx.Response:
        for attempt in range(3):
            try:
                resp = self.client.get(url, params=params)
                if resp.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                    return resp
            except httpx.TransportError:
                if attempt == 2:
                    raise
            time.sleep(1.0 + attempt)
        return resp

    def verify(self, ref: Reference) -> dict:
        try:
            if ref.doi:
                resp = self._get(f"{self.BASE}/{ref.doi}")
                if resp.status_code == 404:
                    return {"status": "not_found", "method": "doi",
                            "note": "The DOI was not found in Crossref. The DOI may be mistyped or registered "
                                    "with another agency; manual checking is required."}
                resp.raise_for_status()
                item = resp.json()["message"]
                return self._compare(ref, item, "doi")
            query = ref.raw[:300]
            resp = self._get(self.BASE, params={"query.bibliographic": query, "rows": 1})
            resp.raise_for_status()
            items = resp.json()["message"].get("items", [])
            if not items:
                return {"status": "not_found", "method": "bibliographic",
                        "note": "No candidate record found in Crossref. This does not mean the source does not "
                                "exist; many sources are not indexed."}
            return self._compare(ref, items[0], "bibliographic")
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            return {"status": "error", "note": f"Verification service unavailable ({type(exc).__name__}). "
                                               "Reference not checked."}

    def _compare(self, ref: Reference, item: dict, method: str) -> dict:
        title = (item.get("title") or [""])[0]
        issued = (item.get("issued", {}).get("date-parts") or [[None]])[0][0]
        title_sim = _similarity(ref.title or ref.raw, title) if title else 0.0
        year_ok = bool(ref.year and issued and str(issued) == ref.year[:4])
        record = {"matched_title": title, "matched_year": issued, "matched_doi": item.get("DOI"),
                  "title_similarity": round(title_sim, 2), "method": method}
        if (method == "doi" and title_sim >= 0.5) or (title_sim >= 0.6 and year_ok):
            return {"status": "verified", **record}
        if method == "doi" or title_sim >= 0.35:
            return {"status": "partial_match", **record,
                    "note": "A related record was found but details differ (title or year). Check manually."}
        return {"status": "not_found", **record,
                "note": "No close match found in Crossref. This does not establish that the source is fabricated."}


def verify_references(references: list[Reference], verifier: CrossrefVerifier | None = None,
                      limit: int = 25) -> None:
    if not get_settings().reference_verification or not references:
        for r in references:
            r.verification = {"status": "not_checked", "note": "Reference verification is disabled."}
        return
    verifier = verifier or CrossrefVerifier()
    targets = references[:limit]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for ref, result in zip(targets, pool.map(verifier.verify, targets)):
            ref.verification = result
    for r in references[limit:]:
        r.verification = {"status": "not_checked", "note": f"Only the first {limit} references are checked."}
