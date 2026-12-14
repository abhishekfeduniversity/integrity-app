"""Evidence-based checks relating to generative-AI and paraphrasing-tool use.

These checks never estimate whether text "was written by AI". They compare the assessment's stated
AI-use conditions with the student's declaration, and locate verbatim textual artefacts (for example
tool boilerplate or tracking parameters) that a human reviewer can inspect directly.
"""

import re
from dataclasses import dataclass

from app.domain import AIUseCondition

TOOL_NAMES = [
    "chatgpt", "gpt-4", "gpt-5", "openai", "copilot", "gemini", "bard", "claude", "perplexity", "llama",
    "deepseek", "grammarly", "quillbot", "wordtune", "jasper", "midjourney", "dall-e", "generative ai",
    "ai tool", "large language model", "llm",
]
PARAPHRASERS = ["quillbot", "wordtune", "spinbot", "paraphrasing tool", "paraphraser", "article spinner",
                "text spinner"]

NONE_DECLARED_RE = re.compile(
    r"\b(did not|didn't|have not|haven't|no)\s+(use[d]?\s+)?(any\s+)?(generative\s+)?(ai|artificial intelligence|"
    r"chatgpt|genai|ai tools?)\b|\bnot used any (generative )?ai\b|\bno ai (was )?used\b",
    re.I,
)

ARTEFACT_PATTERNS: list[tuple[str, str]] = [
    (r"\bas an ai(?: language model)?\b", "Self-description typical of AI assistant output"),
    (r"\bi(?:'m| am) an ai\b", "Self-description typical of AI assistant output"),
    (r"\bmy (?:knowledge|training) (?:cut-?off|data)\b", "Reference to a model knowledge cut-off"),
    (r"\bas of my last (?:update|training|knowledge)\b", "Reference to a model knowledge cut-off"),
    (r"\bregenerate response\b", "Interface text from an AI chat tool"),
    (r"\bi (?:don't|do not|cannot) have (?:personal|real-time|access to)\b", "AI assistant disclaimer phrasing"),
    (r"^\s*(?:certainly|sure)[!,.]\s+here(?:'s| is)\b", "Conversational preamble typical of chat-tool replies"),
    (r"\[(?:insert|your name|student name|add|citation needed)[^\]]{0,40}\]", "Unfilled template placeholder"),
    (r"utm_source=chatgpt\.com", "Link tracking parameter added by ChatGPT"),
    (r"(?:chat\.openai\.com|chatgpt\.com)/(?:share|c)/", "Link to an AI chat conversation"),
    (r"\boaicite\b|contentReference\[|turn\d+search\d+", "Citation markup left over from an AI tool"),
]


@dataclass
class Artefact:
    label: str
    excerpt: str
    start: int
    end: int


def classify_declaration(text: str | None) -> dict:
    if not text or not text.strip():
        return {"status": "absent", "tools": []}
    lower = text.lower()
    tools = sorted({t for t in TOOL_NAMES if re.search(rf"\b{re.escape(t)}\b", lower)})
    if NONE_DECLARED_RE.search(text) and not re.search(r"\b(used|using|assisted|helped|generated)\b.{0,40}"
                                                       r"(chatgpt|copilot|gemini|claude|grammarly|quillbot|ai)",
                                                       lower):
        return {"status": "declared_none", "tools": tools}
    if tools:
        return {"status": "declared_use", "tools": tools}
    return {"status": "unclear", "tools": []}


def find_artefacts(text: str) -> list[Artefact]:
    found: list[Artefact] = []
    for pattern, label in ARTEFACT_PATTERNS:
        for m in re.finditer(pattern, text, re.I | re.M):
            s, e = max(0, m.start() - 80), min(len(text), m.end() + 80)
            found.append(Artefact(label, text[s:e].strip(), m.start(), m.end()))
            if len(found) > 20:
                return found
    return found


def find_tool_mentions(text: str, names: list[str]) -> list[Artefact]:
    out = []
    for name in names:
        for m in re.finditer(rf"\b{re.escape(name)}\b", text, re.I):
            s, e = max(0, m.start() - 80), min(len(text), m.end() + 80)
            out.append(Artefact(f"Mention of '{name}'", text[s:e].strip(), m.start(), m.end()))
    return out[:10]


SIMILARITY_SCORE_RE = re.compile(r"(overall similarity|similarity index|similarity score)[^\d%]{0,30}(\d{1,3})\s*%",
                                 re.I)
AI_SCORE_RE = re.compile(r"(ai[- ]?(?:writing|generated|detection)[^\d%]{0,40})(\d{1,3})\s*%", re.I)


def parse_similarity_report(text: str) -> dict:
    out: dict = {}
    m = SIMILARITY_SCORE_RE.search(text)
    if m:
        out["reported_similarity_percent"] = int(m.group(2))
        out["similarity_excerpt"] = m.group(0)
    a = AI_SCORE_RE.search(text)
    if a:
        out["reported_ai_indicator_percent"] = int(a.group(2))
        out["ai_indicator_excerpt"] = a.group(0)
    return out


def condition_conflict(condition: str, declaration: dict) -> str | None:
    """Return a description if the student's own declaration conflicts with stated conditions."""
    if condition == AIUseCondition.NOT_PERMITTED and declaration["status"] == "declared_use":
        tools = ", ".join(declaration["tools"]) or "generative AI"
        return f"The student's declaration indicates use of {tools}, but the assessment states that no " \
               "generative AI use is permitted."
    return None
