"""Turns engine results into a validated AnalysisReport.

Both synthesisers work only from engine findings (F#) and retrieved policy excerpts (P#). Output is
validated: unknown finding/policy keys are removed and determinative language is rejected.
"""

import json
import re

from pydantic import ValidationError

from app.domain import AI_CONDITION_LABELS, CATEGORY_LABELS, EVIDENCE_ROLE_LABELS
from app.services.analysis.engine import EngineResult, FindingData
from app.services.analysis.schema import (
    AlternativeExplanation,
    AnalysisReport,
    CategoryAssessment,
    Confidence,
    EvidenceSummaryItem,
    Observation,
    PolicyReference,
)
from app.services.llm import AnthropicClient, LLMError, Pseudonymiser, extract_json

SEVERITY_RANK = {"informational": 0, "low": 1, "moderate": 2, "significant": 3}

# Phrases that would present an allegation as an established finding or impose an outcome.
PROHIBITED_RE = re.compile(
    r"\b(is guilty|was guilty|found guilty|has committed (academic )?misconduct|committed (academic )?misconduct|"
    r"definitely (cheated|plagiari[sz]ed|used ai)|proves? that the student|should be (penalised|penalized|"
    r"expelled|suspended|failed)|recommend(ed)? (penalty|sanction)|(impose|apply) (a )?(penalty|sanction)|"
    r"was written by (ai|chatgpt)|is ai[- ]generated)\b",
    re.I,
)

ALTERNATIVES = {
    "text_overlap": [
        "Matching passages may be common phrases, technical definitions or properly attributed quotations "
        "formatted without quotation marks.",
        "The comparison source may itself be derived from the student's work, or both may draw on a shared "
        "third source (e.g. unit materials or a template provided to students).",
    ],
    "collusion": [
        "Similarity between students may result from permitted collaboration, shared study notes, the same "
        "tutorial guidance or common unit resources.",
        "One student may have copied the other without their knowledge; the policy definition of plagiarism "
        "covers copying where the original author is unaware.",
    ],
    "duplicate_submission": [
        "Reuse of previous work may have been permitted by the lecturer, or the overlap may consist of material "
        "the student was asked to build upon.",
    ],
    "citations": [
        "Citation mismatches frequently result from formatting errors, referencing software issues or inexperience "
        "with the required referencing style.",
    ],
    "reference_verification": [
        "Unverified references may be books, reports, web pages or regional publications not indexed by "
        "Crossref, or may contain typographical errors rather than being non-existent.",
    ],
    "ai_artefacts": [
        "AI-related text may have been copied from a source that itself contained AI output, or AI use may have "
        "been permitted for that purpose and acknowledged elsewhere.",
    ],
    "ai_use_conditions": [
        "The recorded AI-use conditions may differ from what was communicated to students (e.g. via Moodle or "
        "in class); confirm the conditions that applied at the time of submission.",
    ],
    "document_metadata": [
        "Metadata may reflect a shared, borrowed or library computer, a template, or a file conversion tool rather "
        "than the person who wrote the work.",
    ],
    "authorship_consistency": [
        "Differences in writing may reflect a different task type, feedback acted upon, permitted editing support, "
        "time pressure, or genuine development over time.",
    ],
    "educator_discussion": [
        "Difficulty explaining work in a discussion can reflect anxiety, language background, disability or the "
        "time elapsed since submission.",
    ],
}

GENERAL_NEXT_STEPS = [
    "Review each highlighted passage and finding against the original documents before relying on it.",
    "Confirm the assessment conditions (including any AI-use rules) that were communicated to students.",
    "Ensure the student has an opportunity to respond to the concern, consistent with natural justice and the "
    "applicable procedure.",
    "If there are reasonable grounds for concern, document the evidence and submit the concern for authorised "
    "review through the University's reporting process rather than deciding the matter yourself.",
]


def _strength(findings: list[FindingData]) -> str:
    relevant = [f for f in findings if f.evidence_basis != "unsupported_assumption"]
    if not relevant:
        return "no_indicators_found"
    top = max(SEVERITY_RANK[f.severity] for f in relevant)
    verified_strong = [f for f in relevant if f.evidence_basis == "verified_observation" and
                       SEVERITY_RANK[f.severity] >= 2]
    if top >= 3 or len(verified_strong) >= 2:
        return "substantial"
    if top == 2:
        return "moderate"
    return "limited"


def _policy_keys_for(category: str, citations: list[dict]) -> list[str]:
    return [c["key"] for c in citations if category in c.get("contexts", [])][:4]


def _confidence(result: EngineResult) -> Confidence:
    sub_count = sum(1 for e in result.evidence if e["role"] == "student_submission" and e["word_count"] > 0)
    comparators = sum(1 for e in result.evidence if e["role"] in ("comparison_source", "peer_submission",
                                                                   "prior_work") and e["word_count"] > 0)
    gaps = len(result.missing_information)
    if sub_count == 0:
        return Confidence(level="low", rationale="No analysable student submission was available.")
    if comparators >= 1 and gaps <= 1 and result.citations:
        return Confidence(level="moderate", rationale=(
            "The submission and at least one comparison document were analysed and relevant policy sections were "
            "retrieved. Confidence is never 'high' for automated indicators alone; human review of the evidence "
            "and the student's response is required."))
    return Confidence(level="low", rationale=(
        f"{gaps} item(s) of potentially relevant information are missing and/or no comparison documents were "
        "supplied, limiting what the automated checks could examine."))


def demo_report(result: EngineResult) -> AnalysisReport:
    ctx = result.case_context
    by_cat: dict[str, list[FindingData]] = {}
    for f in result.findings:
        by_cat.setdefault(f.category, []).append(f)
    cats = list(dict.fromkeys(ctx["categories"] + list(by_cat)))

    assessments = []
    for cat in cats:
        fs = by_cat.get(cat, [])
        strength = _strength(fs)
        raised = cat in ctx["categories"]
        if fs:
            summary = (f"{len(fs)} automated finding(s) relate to this category "
                       f"({', '.join(f.key for f in fs)}). Indicator strength: {strength.replace('_', ' ')}. "
                       "These are indicators for review, not a determination.")
        else:
            summary = ("Raised by the educator. The automated checks did not produce findings for this category; "
                       "this may reflect the evidence supplied rather than the absence of a concern.")
        assessments.append(CategoryAssessment(
            category=cat, label=CATEGORY_LABELS.get(cat, cat), raised_by_educator=raised,
            indicator_strength=strength, summary=summary, supporting_finding_keys=[f.key for f in fs],
            policy_keys=_policy_keys_for(cat, result.citations)))

    observations = [Observation(statement=f"{f.title}. {f.detail}", basis=f.evidence_basis, finding_keys=[f.key])
                    for f in sorted(result.findings, key=lambda f: -SEVERITY_RANK[f.severity])]
    if ctx.get("educator_observations"):
        observations.append(Observation(
            statement="The educator's recorded observations are the educator's account and have not been "
                      "independently verified by the automated checks.", basis="possible_interpretation"))

    alternatives: list[AlternativeExplanation] = []
    for analyser in dict.fromkeys(f.analyser for f in result.findings):
        keys = [f.key for f in result.findings if f.analyser == analyser]
        for text in ALTERNATIVES.get(analyser, []):
            alternatives.append(AlternativeExplanation(explanation=text, finding_keys=keys))

    policy_refs = [PolicyReference(key=c["key"], relevance=(
        "Retrieved for: " + ", ".join(CATEGORY_LABELS.get(x, x.replace("_", " ")) for x in c.get("contexts", []))))
        for c in result.citations]

    next_steps = []
    for f in result.findings:
        if f.analyser == "reference_verification":
            next_steps.append(f"Manually check the unverified references listed in {f.key} using the library "
                              "catalogue or publisher sites.")
        if f.analyser in ("text_overlap", "collusion") and f.evidence_basis == "verified_observation":
            next_steps.append(f"Compare the matched passages in {f.key} side by side with the source document.")
        if f.analyser in ("ai_artefacts", "ai_use_conditions", "authorship_consistency", "document_metadata"):
            next_steps.append(f"Consider discussing {f.key} with the student and documenting their explanation.")
    for c in result.citations:
        if "reporting" in c.get("contexts", []):
            next_steps.append(f"Review the reporting requirements in {c['key']} ({c['policy_title']}"
                              f"{', ' + c['section'] if c.get('section') else ''}).")
            break
    next_steps.extend(GENERAL_NEXT_STEPS)
    next_steps.extend(f"Obtain missing information: {m}" for m in result.missing_information[:3])

    condition = AI_CONDITION_LABELS.get(ctx["ai_use_condition"], ctx["ai_use_condition"])
    overview = (
        f"Case {ctx['reference']} concerns the assessment '{ctx['assessment_name']}' ({ctx['assessment_type']}) in "
        f"{ctx['unit_code']}{' – ' + ctx['unit_title'] if ctx.get('unit_title') else ''}. The educator raised: "
        f"{', '.join(CATEGORY_LABELS.get(c, c) for c in ctx['categories']) or 'no category'}. Recorded AI-use "
        f"condition: {condition}. {len(result.evidence)} evidence file(s) were considered, {len(result.findings)} "
        f"automated finding(s) were produced and {len(result.citations)} policy section(s) were retrieved. This "
        "analysis identifies potential concerns for review only; it does not establish that misconduct occurred."
    )
    evidence_summary = [EvidenceSummaryItem(
        evidence_file_id=e["evidence_file_id"], filename=e["filename"],
        role=EVIDENCE_ROLE_LABELS.get(e["role"], e["role"]),
        summary=(f"{e['file_type'].upper()}, {e['word_count']} words extracted"
                 f"{', ' + str(e['page_count']) + ' page(s)' if e.get('page_count') else ''}; status: "
                 f"{e['processing_status']}." + (f" Description: {e['description']}" if e.get("description") else "")))
        for e in result.evidence]

    return AnalysisReport(
        case_overview=overview, evidence_summary=evidence_summary, category_assessments=assessments,
        observations=observations, policy_references=policy_refs, alternative_explanations=alternatives,
        missing_information=result.missing_information, confidence=_confidence(result),
        limitations=result.limitations + [
            "This report was composed by the deterministic demo synthesiser from the automated findings and "
            "retrieved policy text; no large language model was used."],
        next_steps=list(dict.fromkeys(next_steps))[:12], generated_by="demo-synthesiser")


SYSTEM_PROMPT = """You are the Federation University Academic Integrity Assistant, a decision-support tool for \
university staff. You prepare structured, evidence-based analyses of POTENTIAL academic integrity concerns.

Strict rules:
- Use ONLY the findings (keys F1, F2, ...) and policy excerpts (keys P1, P2, ...) provided. Never invent evidence, \
sources, policy clauses, timeframes, sanctions or procedures.
- Every observation and category assessment must cite the finding keys it relies on. Policy statements must cite \
the policy keys they rely on.
- Classify each observation as verified_observation (directly observable in the evidence), \
possible_interpretation (an inference a reviewer might draw) or unsupported_assumption (a claim the evidence \
does not support, flagged so reviewers do not rely on it).
- Never state or imply that the student is guilty, has committed misconduct, or that text was written by AI. \
Never recommend penalties or sanctions. AI-detection scores are not proof.
- Always provide alternative, innocent explanations and identify missing information.
- Student identifiers have been replaced with placeholders such as [STUDENT]; keep them.
Respond with a single JSON object only."""


def _llm_payload(result: EngineResult, pseudo: Pseudonymiser) -> dict:
    ctx = {k: v for k, v in result.case_context.items() if k not in ("student_name", "student_number")}
    return pseudo.apply_obj({
        "case": ctx,
        "evidence": [{k: e[k] for k in ("evidence_file_id", "filename", "role", "word_count", "description")}
                     for e in result.evidence],
        "findings": [{"key": f.key, "category": f.category, "analyser": f.analyser, "basis": f.evidence_basis,
                      "severity": f.severity, "title": f.title, "detail": f.detail,
                      "evidence_excerpts": [r.get("excerpt", "")[:300] for r in f.evidence_refs[:4]]}
                     for f in result.findings],
        "policy_excerpts": [{"key": c["key"], "policy": c["policy_title"], "section": c.get("section"),
                             "clause": c.get("clause"), "text": c["excerpt"][:1200]} for c in result.citations],
        "missing_information": result.missing_information,
        "limitations": result.limitations,
    })


SCHEMA_HINT = {
    "case_overview": "string",
    "evidence_summary": [{"evidence_file_id": 0, "filename": "string", "role": "string", "summary": "string"}],
    "category_assessments": [{"category": "string (category code)", "label": "string", "raised_by_educator": True,
                              "indicator_strength": "no_indicators_found|limited|moderate|substantial",
                              "summary": "string", "supporting_finding_keys": ["F1"], "policy_keys": ["P1"]}],
    "observations": [{"statement": "string", "basis": "verified_observation|possible_interpretation|"
                                                      "unsupported_assumption", "finding_keys": ["F1"]}],
    "policy_references": [{"key": "P1", "relevance": "string"}],
    "alternative_explanations": [{"explanation": "string", "finding_keys": ["F1"]}],
    "missing_information": ["string"],
    "confidence": {"level": "low|moderate|high", "rationale": "string"},
    "limitations": ["string"],
    "next_steps": ["string"],
}


def llm_report(result: EngineResult, client: AnthropicClient, pseudo: Pseudonymiser) -> AnalysisReport:
    user = ("Prepare the analysis report for this case. Input data:\n" + json.dumps(_llm_payload(result, pseudo))
            + "\n\nReturn JSON exactly matching this structure:\n" + json.dumps(SCHEMA_HINT))
    raw = client.complete(SYSTEM_PROMPT, [{"role": "user", "content": user}], max_tokens=6000)
    try:
        report = AnalysisReport.model_validate(extract_json(raw))
    except ValidationError as exc:
        raise LLMError("The model response did not match the report schema.") from exc
    report.generated_by = f"anthropic:{client.model}"
    return report


def validate_report(report: AnalysisReport, result: EngineResult) -> AnalysisReport:
    """Remove untraceable references and reject determinative language."""
    finding_keys = {f.key for f in result.findings}
    policy_keys = {c["key"] for c in result.citations}
    evidence_ids = {e["evidence_file_id"] for e in result.evidence}
    notes: list[str] = []

    def keep(keys: list[str], valid: set[str], where: str) -> list[str]:
        bad = [k for k in keys if k not in valid]
        if bad:
            notes.append(f"Removed unknown reference(s) {', '.join(bad)} from {where}.")
        return [k for k in keys if k in valid]

    for ca in report.category_assessments:
        ca.supporting_finding_keys = keep(ca.supporting_finding_keys, finding_keys, f"category '{ca.category}'")
        ca.policy_keys = keep(ca.policy_keys, policy_keys, f"category '{ca.category}'")
    for ob in report.observations:
        ob.finding_keys = keep(ob.finding_keys, finding_keys, "observations")
        if ob.basis == "verified_observation" and not ob.finding_keys:
            ob.basis = "possible_interpretation"
            notes.append("Re-classified an observation without supporting findings as a possible interpretation.")
    for alt in report.alternative_explanations:
        alt.finding_keys = keep(alt.finding_keys, finding_keys, "alternative explanations")
    before = len(report.policy_references)
    report.policy_references = [p for p in report.policy_references if p.key in policy_keys]
    if len(report.policy_references) < before:
        notes.append("Removed policy references that were not among the retrieved policy sections.")
    report.evidence_summary = [e for e in report.evidence_summary if e.evidence_file_id in evidence_ids]
    if report.confidence.level == "high":
        report.confidence.level = "moderate"
        notes.append("Confidence capped at 'moderate': automated indicators alone cannot support high confidence.")

    text_fields = [report.case_overview, report.confidence.rationale] + [o.statement for o in report.observations] \
        + [c.summary for c in report.category_assessments] + report.next_steps
    offending = [t for t in text_fields if PROHIBITED_RE.search(t)]
    if offending:
        raise LLMError("The generated report contained determinative or penalty language and was rejected.")
    report.validation_notes = notes
    return report
