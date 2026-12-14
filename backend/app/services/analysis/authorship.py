"""Authorship-consistency indicators: document metadata and comparison with the student's prior work.

Stylistic variation has many innocent causes (different task types, feedback, growth, editing help that
is permitted, language support). These indicators only identify where a reviewer may wish to look
more closely, typically through a conversation with the student about their work.
"""

import math
import re
import statistics
from functools import lru_cache

from spellchecker import SpellChecker

FUNCTION_WORDS = (
    "the of and to a in that is it for as with was on be by this are which or from at an not have but "
    "their can its also however these such has been more would should may other into than there they "
    "we our i my you"
).split()
SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“(])")
WORD_RE = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")
AU_SPELLING_RE = re.compile(r"\b\w+(?:isation|ise[sd]?|ising|our|ours|ourable|yse[sd]?|tre|logue)\b", re.I)
US_SPELLING_RE = re.compile(r"\b\w+(?:ization|ize[sd]?|izing|or|ors|orable|yze[sd]?|ter|log)\b", re.I)
# Common words where the regexes above give false positives.
SPELLING_EXCEPTIONS = {"our", "ours", "four", "your", "yours", "hour", "hours", "pour", "tour", "four", "or", "for",
                       "nor", "door", "floor", "poor", "major", "minor", "author", "authors", "factor", "factors",
                       "sector", "sectors", "actor", "actors", "doctor", "error", "errors", "mirror", "motor",
                       "after", "later", "water", "better", "matter", "letter", "other", "otherwise", "however",
                       "rise", "wise", "otherwise", "precise", "exercise", "advertise", "advise", "surprise",
                       "enterprise", "expertise", "concise", "promise", "premise", "size", "prize", "seize",
                       "blog", "dialog", "catalog", "analog", "inter", "enter", "center", "centre", "theatre",
                       "meter", "metre", "liter", "litre", "fiber", "fibre"}

MIN_PROFILE_WORDS = 150

GENERIC_AUTHORS = {"user", "admin", "administrator", "microsoft office user", "windows user", "owner", "author",
                   "unknown", "python-docx", ""}


@lru_cache(maxsize=1)
def _spell() -> SpellChecker:
    return SpellChecker(language="en")


def profile(text: str) -> dict:
    words = WORD_RE.findall(text)
    lower = [w.lower() for w in words]
    sentences = [s for s in SENT_SPLIT_RE.split(text) if len(WORD_RE.findall(s)) >= 3]
    sent_lengths = [len(WORD_RE.findall(s)) for s in sentences]
    n = len(lower) or 1
    sample = lower[:1000]
    fw_counts = {w: 0 for w in FUNCTION_WORDS}
    for w in lower:
        if w in fw_counts:
            fw_counts[w] += 1
    au = [m.group(0).lower() for m in AU_SPELLING_RE.finditer(text) if m.group(0).lower() not in SPELLING_EXCEPTIONS]
    us = [m.group(0).lower() for m in US_SPELLING_RE.finditer(text) if m.group(0).lower() not in SPELLING_EXCEPTIONS]
    candidates = [w for w in set(lower) if len(w) > 3 and w.isalpha()]
    unknown = _spell().unknown(candidates) if candidates else set()
    return {
        "word_count": len(words),
        "sentence_count": len(sentences),
        "mean_sentence_length": round(statistics.mean(sent_lengths), 2) if sent_lengths else 0.0,
        "sentence_length_sd": round(statistics.pstdev(sent_lengths), 2) if len(sent_lengths) > 1 else 0.0,
        "type_token_ratio": round(len(set(sample)) / len(sample), 3) if sample else 0.0,
        "mean_word_length": round(sum(len(w) for w in lower) / n, 2),
        "semicolons_per_1000_words": round(text.count(";") * 1000 / n, 2),
        "function_word_rates": {w: c / n for w, c in fw_counts.items()},
        "au_uk_spelling_count": len(au),
        "us_spelling_count": len(us),
        "unrecognised_word_rate_per_1000": round(len(unknown) * 1000 / max(len(set(lower)), 1), 2),
    }


def _cosine(a: dict, b: dict) -> float:
    keys = set(a) | set(b)
    dot = sum(a.get(k, 0) * b.get(k, 0) for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def compare_profiles(current: dict, prior: dict) -> list[dict]:
    """Return notable differences, each with the measured values so a reviewer can judge them."""
    diffs: list[dict] = []
    if current["word_count"] < MIN_PROFILE_WORDS or prior["word_count"] < MIN_PROFILE_WORDS:
        return diffs

    def rel(a: float, b: float) -> float:
        return abs(a - b) / max(abs(b), 1e-6)

    checks = [
        ("mean_sentence_length", "Average sentence length (words)", 0.35),
        ("type_token_ratio", "Vocabulary variety (type–token ratio, first 1,000 words)", 0.18),
        ("mean_word_length", "Average word length (characters)", 0.12),
    ]
    for key, label, threshold in checks:
        if rel(current[key], prior[key]) >= threshold:
            diffs.append({"feature": label, "submission": current[key], "prior_work": prior[key]})
    fw_sim = _cosine(current["function_word_rates"], prior["function_word_rates"])
    if fw_sim < 0.85:
        diffs.append({"feature": "Function-word usage profile (cosine similarity)", "submission": round(fw_sim, 3),
                      "prior_work": 1.0})
    cur_pref = _spelling_pref(current)
    prior_pref = _spelling_pref(prior)
    if cur_pref and prior_pref and cur_pref != prior_pref:
        diffs.append({"feature": "Predominant spelling convention", "submission": cur_pref, "prior_work": prior_pref})
    return diffs


def _spelling_pref(p: dict) -> str | None:
    au, us = p["au_uk_spelling_count"], p["us_spelling_count"]
    if au + us < 4:
        return None
    if au >= 2 * us:
        return "Australian/British"
    if us >= 2 * au:
        return "American"
    return None


def _name_tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", name.lower()) if len(t) > 1}


def metadata_observations(meta: dict, student_name: str, word_count: int) -> list[dict]:
    obs: list[dict] = []
    student = _name_tokens(student_name)
    for field, label in (("author", "Author"), ("last_modified_by", "Last modified by")):
        value = (meta.get(field) or "").strip()
        if value and value.lower() not in GENERIC_AUTHORS and student and not (_name_tokens(value) & student):
            obs.append({"field": field, "value": value,
                        "observation": f"Document metadata field '{label}' is '{value}', which does not match the "
                                       "student's name."})
    minutes = meta.get("total_editing_minutes")
    if isinstance(minutes, int) and word_count >= 300 and word_count / max(minutes, 1) > 60:
        obs.append({"field": "total_editing_minutes", "value": minutes,
                    "observation": f"The document records {minutes} minute(s) of total editing time for a "
                                   f"{word_count}-word document."})
    return obs


def shared_unusual_words(a: str, b: str, exclude_text: str = "") -> list[str]:
    """Words unknown to a general English dictionary that appear in both texts (e.g. shared misspellings)."""
    wa = {w.lower() for w in WORD_RE.findall(a) if len(w) > 3 and w.islower()}
    wb = {w.lower() for w in WORD_RE.findall(b) if len(w) > 3 and w.islower()}
    excluded = {w.lower() for w in WORD_RE.findall(exclude_text)}
    common = (wa & wb) - excluded
    return sorted(_spell().unknown(common))[:25] if common else []


DISCUSSION_CONCERN_RE = re.compile(
    r"(unable to|could not|couldn't|did not|didn't|struggled to)\s+(explain|describe|recall|answer|discuss|define)",
    re.I,
)


def discussion_indicators(notes: str | None) -> list[str]:
    if not notes:
        return []
    out = []
    for m in DISCUSSION_CONCERN_RE.finditer(notes):
        s, e = max(0, m.start() - 100), min(len(notes), m.end() + 120)
        out.append(notes[s:e].strip())
    return out[:5]
