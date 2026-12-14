"""Policy-grounded conversational assistant.

Answers are built only from retrieved policy sections, which are cited as [P#]. The demo provider is
extractive: it quotes the most relevant sentences of the retrieved policy text rather than generating
new claims.
"""

import json
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.services.embeddings import tokenize
from app.services.llm import AnthropicClient, LLMError, active_provider, extract_json
from app.services.retrieval import retrieve

MIN_RELEVANCE = 0.2
DECISION_RE = re.compile(
    r"\b(guilty|penalt(y|ies)|sanction|punish|expel|suspend|fail (him|her|them|the student)|should i report|"
    r"is (this|it) (misconduct|cheating|plagiarism)|did (he|she|they) cheat|constitute)\b", re.I)
VAGUE_RE = re.compile(r"\b(this|my) (situation|case|student|issue)\b", re.I)


@dataclass
class AssistantAnswer:
    content: str
    citations: list[dict]
    clarifying_questions: list[str] = field(default_factory=list)
    provider: str = "demo"
    grounded: bool = True


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;:])\s+(?=[A-Z0-9•(])|\n+", text)
    return [p.strip(" •-") for p in parts if len(p.strip()) > 25]


def _clarifying(question: str) -> list[str]:
    qs: list[str] = []
    words = len(question.split())
    lower = question.lower()
    if VAGUE_RE.search(question) or words < 6:
        qs.append("What type of assessment is involved, and what did you observe that raised the concern?")
    if re.search(r"\b(ai|chatgpt|generative|genai)\b", lower) and "permitted" not in lower and "allowed" not in lower:
        qs.append("What AI-use conditions were communicated to students for this assessment?")
    if re.search(r"\b(plagiar|copied|similar)", lower) and not re.search(r"source|turnitin|report", lower):
        qs.append("Do you have the suspected source document(s) or a similarity report to compare against?")
    return qs[:3]


def demo_answer(question: str, retrieved) -> AssistantAnswer:
    citations = [rc.citation(f"P{i + 1}") for i, rc in enumerate(retrieved)]
    clarifying = _clarifying(question)
    lines: list[str] = []
    if DECISION_RE.search(question):
        lines.append("I can't determine whether misconduct has occurred or what outcome should apply — those "
                     "decisions are made by authorised University staff following the applicable procedure, after "
                     "the student has had an opportunity to respond. The policy material below may help you "
                     "decide whether there are reasonable grounds to report a concern.")
    if not citations:
        lines.append("I could not find policy material in the knowledge base that addresses this question, so I "
                     "can't give a policy-based answer. Try rephrasing, or ask an administrator to add the "
                     "relevant policy document.")
        return AssistantAnswer("\n\n".join(lines), [], clarifying or [
            "Could you describe the situation in more detail (assessment type, concern, evidence available)?"],
                               grounded=False)

    q_tokens = set(tokenize(question))
    lines.append("Here is what the retrieved University policy material says:")
    used: list[dict] = []
    for c in citations[:4]:
        scored = []
        for s in _sentences(c["excerpt"]):
            overlap = len(q_tokens & set(tokenize(s)))
            if overlap:
                scored.append((overlap, s))
        scored.sort(key=lambda x: -x[0])
        picks = [s for _, s in scored[:2]]
        if not picks:
            continue
        used.append(c)
        where = c["policy_title"] + (f", {c['section']}" if c.get("section") else "")
        for s in picks:
            lines.append(f"- {s} [{c['key']}]")
        lines.append(f"  _Source: {where}_")
    if not used:
        lines = lines[:-1] + ["The retrieved policy sections are listed below, but none directly addresses your "
                              "question. Please review them or rephrase your question."]
        used = citations[:3]
    lines.append("This answer quotes retrieved policy text and is not legal or procedural advice. Confirm "
                 "requirements against the official policy before acting.")
    return AssistantAnswer("\n".join(lines), used, clarifying)


ASSISTANT_SYSTEM = """You are the Federation Academic Integrity Assistant for Federation University staff.
Answer ONLY from the policy excerpts provided (keys P1, P2, ...), citing them inline as [P1]. If the excerpts do \
not answer the question, say so plainly. Never invent policy requirements, timeframes, sanctions or procedures. \
Never decide whether a student committed misconduct or what penalty applies; explain that authorised staff decide \
after the student has had an opportunity to respond. Explain uncertainty. If information is insufficient, ask up \
to three clarifying questions. Respond as JSON: {"answer": "markdown string with [P#] citations", \
"clarifying_questions": ["..."], "cited_keys": ["P1"]}"""


def llm_answer(question: str, history: list[dict], retrieved) -> AssistantAnswer:
    citations = [rc.citation(f"P{i + 1}") for i, rc in enumerate(retrieved)]
    excerpts = [{"key": c["key"], "policy": c["policy_title"], "section": c.get("section"), "text": c["excerpt"]}
                for c in citations]
    messages = [{"role": m["role"], "content": m["content"]} for m in history[-6:]]
    messages.append({"role": "user", "content": f"Policy excerpts:\n{json.dumps(excerpts)}\n\nQuestion: {question}"})
    client = AnthropicClient()
    data = extract_json(client.complete(ASSISTANT_SYSTEM, messages, max_tokens=1500))
    answer = str(data.get("answer", "")).strip()
    if not answer:
        raise LLMError("Empty answer")
    valid = {c["key"] for c in citations}
    cited = [k for k in re.findall(r"\[(P\d+)\]", answer)]
    invalid = sorted(set(cited) - valid)
    if invalid:
        answer = re.sub(r"\[(P\d+)\]", lambda m: m.group(0) if m.group(1) in valid else "", answer)
        answer += "\n\n_Note: unsupported citation markers were removed._"
    used = [c for c in citations if c["key"] in set(cited)] or citations[:3]
    return AssistantAnswer(answer, used, [str(q) for q in data.get("clarifying_questions", [])][:3],
                           provider=f"anthropic:{client.model}")


def answer_question(db: Session, question: str, history: list[dict]) -> AssistantAnswer:
    retrieved = retrieve(db, question, k=5, min_relevance=MIN_RELEVANCE)
    if active_provider().name == "anthropic" and retrieved:
        try:
            return llm_answer(question, history, retrieved)
        except LLMError:
            pass
    return demo_answer(question, retrieved)
