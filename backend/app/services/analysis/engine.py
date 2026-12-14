"""Analysis orchestrator: runs the deterministic evidence analysers, retrieves relevant policy sections and
hands the traceable results to the report synthesiser."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.domain import CATEGORY_LABELS, AIUseCondition, Category, EvidenceRole
from app.models import Case, EvidenceFile
from app.services.analysis import ai_use, authorship, citations, text_match
from app.services.retrieval import retrieve

SIGNIFICANT_COVERAGE = 0.25
MODERATE_COVERAGE = 0.10

CATEGORY_QUERIES: dict[str, str] = {
    Category.PLAGIARISM: "plagiarism definition presenting work of another person without proper acknowledgement",
    Category.UNAUTHORISED_AI: "unauthorised use of artificial intelligence GenAI without acknowledgement of the tool",
    Category.CONTRACT_CHEATING: "contract cheating another person create assessable content third party",
    Category.COLLUSION: "collusion unauthorised collaboration working with others presenting as own work",
    Category.FABRICATION: "fabrication falsification misrepresentation citations to non-existent or incorrect sources",
    Category.EXAM_CHEATING: "examination test cheating unauthorised material communicating during exam",
    Category.DUPLICATE_SUBMISSION: "duplicate submission resubmitting previously assessed work without permission",
    Category.IMPERSONATION: "impersonation pretending to be another student completing assessment",
    Category.ACADEMIC_FRAUD: "academic fraud false representation unfair advantage",
    Category.PARAPHRASING_SOFTWARE: "paraphrasing tools text spinners techniques to disguise plagiarised work",
    Category.OTHER: "academic misconduct breach of academic integrity",
}
PROCEDURAL_QUERIES = [
    ("reporting", "staff member suspects misconduct gather supporting information report reporting portal evidence"),
    ("fairness", "natural justice procedural fairness student opportunity to respond good faith"),
    ("warning_signs", "warning signs detection strategies academic misconduct review student work"),
]


@dataclass
class FindingData:
    key: str
    category: str
    analyser: str
    evidence_basis: str
    title: str
    detail: str
    severity: str
    evidence_refs: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


@dataclass
class EvidenceDoc:
    file: EvidenceFile
    text: str
    metadata: dict

    @property
    def id(self) -> int:
        return self.file.id

    @property
    def name(self) -> str:
        return self.file.original_filename


@dataclass
class EngineResult:
    findings: list[FindingData]
    citations: list[dict]
    evidence: list[dict]
    missing_information: list[str]
    limitations: list[str]
    analysers_run: list[str]
    reference_checks: list[dict]
    overlap_summary: list[dict]
    case_context: dict
    generated_at: str

    def to_json(self) -> dict:
        return {
            "findings": [asdict(f) for f in self.findings],
            "citations": self.citations,
            "evidence": self.evidence,
            "missing_information": self.missing_information,
            "limitations": self.limitations,
            "analysers_run": self.analysers_run,
            "reference_checks": self.reference_checks,
            "overlap_summary": self.overlap_summary,
            "case_context": self.case_context,
            "generated_at": self.generated_at,
        }


class _Findings:
    def __init__(self):
        self.items: list[FindingData] = []

    def add(self, **kwargs) -> FindingData:
        f = FindingData(key=f"F{len(self.items) + 1}", **kwargs)
        self.items.append(f)
        return f


def _ref(doc: EvidenceDoc, excerpt: str, start: int | None = None, end: int | None = None, **extra) -> dict:
    return {"evidence_file_id": doc.id, "filename": doc.name, "excerpt": excerpt[:600],
            "char_start": start, "char_end": end, **extra}


def _overlap_findings(fs: _Findings, sub: EvidenceDoc, others: list[EvidenceDoc], category: str, analyser: str,
                      summary: list[dict], relation: str) -> None:
    for other in others:
        result = text_match.compare(sub.text, other.text)
        unacknowledged = [p for p in result.passages if not p.quoted and not p.citation_nearby]
        summary.append({
            "submission_file_id": sub.id, "comparison_file_id": other.id, "comparison_filename": other.name,
            "relation": relation, "coverage": round(result.coverage, 4), "passages": len(result.passages),
            "unacknowledged_passages": len(unacknowledged), "matched_words": result.matched_tokens,
            "submission_words": result.submission_tokens,
        })
        if not result.passages:
            continue
        cov = result.coverage
        severity = "significant" if cov >= SIGNIFICANT_COVERAGE else "moderate" if cov >= MODERATE_COVERAGE else "low"
        top = sorted(result.passages, key=lambda p: p.token_length, reverse=True)[:8]
        refs = [
            _ref(sub, p.submission_excerpt, p.sub_char_start, p.sub_char_end, comparison_file_id=other.id,
                 comparison_filename=other.name, comparison_excerpt=p.source_excerpt[:600],
                 words=p.token_length, exact_ratio=p.exact_ratio, quoted=p.quoted,
                 citation_nearby=p.citation_nearby)
            for p in top
        ]
        fs.add(
            category=category, analyser=analyser, evidence_basis="verified_observation", severity=severity,
            title=f"{len(result.passages)} matching passage(s) with '{other.name}' "
                  f"({cov:.0%} of submission words)",
            detail=(f"{result.matched_tokens} of {result.submission_tokens} words in '{sub.name}' fall within "
                    f"passages of 10+ words that also appear in '{other.name}' ({relation}). "
                    f"{len(unacknowledged)} of these passages have no quotation marks or nearby in-text citation. "
                    "This measures overlap with this supplied document only."),
            evidence_refs=refs,
            metrics={"coverage": round(cov, 4), "passages": len(result.passages),
                     "unacknowledged_passages": len(unacknowledged), "matched_words": result.matched_tokens},
        )
        if unacknowledged and category == Category.PLAGIARISM:
            fs.add(
                category=category, analyser=analyser, evidence_basis="possible_interpretation",
                severity="moderate" if len(unacknowledged) >= 2 else "low",
                title=f"{len(unacknowledged)} matching passage(s) appear to lack acknowledgement",
                detail=("Passages matching the comparison source were found without quotation marks or an in-text "
                        "citation within the surrounding text. The reviewer should confirm whether the source is "
                        "acknowledged elsewhere (e.g. in the reference list or a footnote)."),
                evidence_refs=[_ref(sub, p.submission_excerpt, p.sub_char_start, p.sub_char_end,
                                    comparison_file_id=other.id, comparison_filename=other.name)
                               for p in unacknowledged[:5]],
            )


def run_engine(db: Session, case: Case, verifier: citations.CrossrefVerifier | None = None) -> EngineResult:
    fs = _Findings()
    missing: list[str] = []
    limitations: list[str] = [
        "Text overlap is measured only against the documents supplied to this case; no internet-wide or "
        "institutional database comparison was performed.",
        "No AI-authorship detection was performed. Writing style and AI-detector scores are not reliable proof "
        "of authorship.",
        "Automated indicators identify material for human review; they do not establish that misconduct occurred.",
    ]
    analysers: list[str] = []
    overlap_summary: list[dict] = []
    reference_checks: list[dict] = []

    docs: dict[str, list[EvidenceDoc]] = {}
    evidence_meta: list[dict] = []
    for f in case.evidence:
        text = f.extract.text if f.extract else ""
        meta = f.extract.doc_metadata if f.extract else {}
        docs.setdefault(f.evidence_role, []).append(EvidenceDoc(f, text, meta or {}))
        evidence_meta.append({
            "evidence_file_id": f.id, "filename": f.original_filename, "role": f.evidence_role,
            "file_type": f.file_type, "processing_status": f.processing_status,
            "word_count": f.extract.word_count if f.extract else 0,
            "page_count": f.extract.page_count if f.extract else None,
            "description": f.description, "opening_text": (text[:280] + "…") if len(text) > 280 else text,
        })
        if f.file_type == "image":
            limitations.append(f"'{f.original_filename}' is an image; OCR is not configured, so its content "
                               "was not analysed automatically and requires visual review.")
        elif f.processing_status == "failed":
            limitations.append(f"Text could not be extracted from '{f.original_filename}'.")

    submissions = [d for d in docs.get(EvidenceRole.SUBMISSION, []) if d.text.strip()]
    comparisons = [d for d in docs.get(EvidenceRole.COMPARISON_SOURCE, []) if d.text.strip()]
    peers = [d for d in docs.get(EvidenceRole.PEER_SUBMISSION, []) if d.text.strip()]
    priors = [d for d in docs.get(EvidenceRole.PRIOR_WORK, []) if d.text.strip()]
    reports = [d for d in docs.get(EvidenceRole.SIMILARITY_REPORT, []) if d.text.strip()]
    declarations = [d for d in docs.get(EvidenceRole.AI_DECLARATION, []) if d.text.strip()]
    instructions_text = "\n".join(d.text for d in docs.get(EvidenceRole.INSTRUCTIONS, []))
    instructions_text += "\n" + (case.assessment.instructions or "")
    categories = set(case.category_values)
    student_name = case.student.full_name

    if not submissions:
        missing.append("No student submission with extractable text has been uploaded (evidence type "
                       "'Student submission'). Most automated checks require it.")

    for sub in submissions:
        # Plagiarism: overlap with supplied comparison sources.
        if comparisons:
            analysers.append("text_overlap_sources")
            _overlap_findings(fs, sub, comparisons, Category.PLAGIARISM, "text_overlap", overlap_summary,
                              "comparison source")
        elif Category.PLAGIARISM in categories:
            missing.append("No comparison source documents were supplied, so matching passages could not be "
                           "located. Upload the suspected source(s) as 'Comparison source document'.")

        # Collusion: overlap with other students' submissions + shared unusual words.
        if peers:
            analysers.append("collusion_comparison")
            _overlap_findings(fs, sub, peers, Category.COLLUSION, "collusion", overlap_summary, "peer submission")
            for peer in peers:
                shared = authorship.shared_unusual_words(sub.text, peer.text, instructions_text)
                if len(shared) >= 2:
                    fs.add(category=Category.COLLUSION, analyser="collusion", evidence_basis="verified_observation",
                           severity="moderate" if len(shared) >= 4 else "low",
                           title=f"{len(shared)} unusual or misspelt word(s) shared with '{peer.name}'",
                           detail=("Both documents contain the following words that are not in a general English "
                                   f"dictionary and do not appear in the assessment instructions: {', '.join(shared)}. "
                                   "Shared errors can indicate shared drafting, but may also reflect shared course "
                                   "materials, technical terms or names."),
                           evidence_refs=[_ref(sub, ", ".join(shared), comparison_file_id=peer.id,
                                               comparison_filename=peer.name)],
                           metrics={"shared_words": shared})
        elif Category.COLLUSION in categories:
            missing.append("No other student submissions were supplied for comparison. Upload them as "
                           "'Another student's submission' to examine possible collusion.")

        # Duplicate submission: overlap with the student's own prior work.
        if priors:
            analysers.append("duplicate_submission")
            _overlap_findings(fs, sub, priors, Category.DUPLICATE_SUBMISSION, "duplicate_submission",
                              overlap_summary, "student's prior work")

        # Citations and references.
        analysers.append("citations")
        year_limit = case.submission_date.year if case.submission_date else None
        ca = citations.analyse_citations(sub.text, year_limit)
        citations.verify_references(ca.references, verifier)
        for r in ca.references:
            reference_checks.append({"submission_file_id": sub.id, "index": r.index, "raw": r.raw,
                                     "first_author": r.first_author, "year": r.year, "title": r.title,
                                     "doi": r.doi, "url": r.url, "verification": r.verification})
        if not ca.has_reference_section and len(sub.text.split()) > 400:
            fs.add(category=Category.PLAGIARISM, analyser="citations", evidence_basis="verified_observation",
                   severity="low", title="No reference list section was located",
                   detail=f"No heading such as 'References' or 'Bibliography' was found in '{sub.name}'. "
                          "The assessment may not require one, or it may use a different heading.",
                   evidence_refs=[_ref(sub, sub.text[-300:])])
        if ca.unmatched_citations:
            fs.add(category=Category.FABRICATION, analyser="citations", evidence_basis="verified_observation",
                   severity="low" if len(ca.unmatched_citations) < 3 else "moderate",
                   title=f"{len(ca.unmatched_citations)} in-text citation(s) have no matching reference entry",
                   detail="These in-text citations could not be matched (by author and year) to an entry in the "
                          "reference list. This may reflect formatting errors rather than misrepresentation.",
                   evidence_refs=[_ref(sub, c["text"], c["offset"]) for c in ca.unmatched_citations[:8]])
        if ca.future_dated:
            fs.add(category=Category.FABRICATION, analyser="citations", evidence_basis="verified_observation",
                   severity="moderate", title=f"{len(ca.future_dated)} reference(s) dated after the submission year",
                   detail="These reference entries carry a publication year later than the submission date.",
                   evidence_refs=[_ref(sub, ca.references[i - 1].raw) for i in ca.future_dated])
        unverified = [r for r in ca.references if r.verification.get("status") == "not_found"]
        partial = [r for r in ca.references if r.verification.get("status") == "partial_match"]
        checked = [r for r in ca.references if r.verification.get("status") in ("verified", "partial_match",
                                                                                   "not_found")]
        if unverified or partial:
            fs.add(category=Category.FABRICATION, analyser="reference_verification",
                   evidence_basis="possible_interpretation",
                   severity="moderate" if len(unverified) >= max(2, len(checked) // 2) else "low",
                   title=f"{len(unverified)} reference(s) could not be verified; {len(partial)} only partially matched",
                   detail="These references could not be matched to bibliographic metadata in Crossref, or matched "
                          "a record with a different title/year. This is NOT evidence that a source is fabricated: "
                          "books, reports, web pages and many journals are not indexed. Each should be checked "
                          "manually (e.g. library catalogue, publisher site, DOI resolver).",
                   evidence_refs=[_ref(sub, r.raw, status=r.verification.get("status"),
                                       matched_title=r.verification.get("matched_title"))
                                  for r in (unverified + partial)[:10]],
                   metrics={"checked": len(checked), "not_found": len(unverified), "partial": len(partial)})
        if any(r.verification.get("status") == "error" for r in ca.references):
            limitations.append("Some references could not be checked because the verification service was "
                               "unavailable.")

        # Verbatim artefacts of AI/chat tools.
        analysers.append("ai_artefacts")
        artefacts = ai_use.find_artefacts(sub.text)
        if artefacts:
            fs.add(category=Category.UNAUTHORISED_AI, analyser="ai_artefacts", evidence_basis="verified_observation",
                   severity="moderate",
                   title=f"{len(artefacts)} verbatim text artefact(s) associated with AI/chat tools",
                   detail="The submission contains text that commonly originates from AI chat-tool interfaces or "
                          "output (listed in the evidence). Their presence is an observable fact; whether a tool was "
                          "used, and whether such use was permitted and acknowledged, requires human review and the "
                          "student's account.",
                   evidence_refs=[_ref(sub, a.excerpt, a.start, a.end, label=a.label) for a in artefacts[:8]])
        para_mentions = ai_use.find_tool_mentions(sub.text, ai_use.PARAPHRASERS)
        if para_mentions:
            fs.add(category=Category.PARAPHRASING_SOFTWARE, analyser="ai_artefacts",
                   evidence_basis="verified_observation", severity="low",
                   title="Paraphrasing tool named in the submission",
                   detail="The submission text names a paraphrasing tool. Context should be reviewed.",
                   evidence_refs=[_ref(sub, a.excerpt, a.start, a.end) for a in para_mentions])

        # Document metadata.
        analysers.append("document_metadata")
        meta_obs = authorship.metadata_observations(sub.metadata, student_name, len(sub.text.split()))
        if meta_obs:
            fs.add(category=Category.CONTRACT_CHEATING, analyser="document_metadata",
                   evidence_basis="verified_observation", severity="low",
                   title="Document metadata warrants clarification",
                   detail=" ".join(o["observation"] for o in meta_obs) + " Metadata is easily affected by shared "
                          "or borrowed computers, templates, file conversion or copying text between documents.",
                   evidence_refs=[_ref(sub, f"{o['field']}: {o['value']}") for o in meta_obs],
                   metrics={"metadata": sub.metadata})

        # Consistency with prior work.
        if priors:
            analysers.append("authorship_consistency")
            cur = authorship.profile(sub.text)
            for prior in priors:
                diffs = authorship.compare_profiles(cur, authorship.profile(prior.text))
                if len(diffs) >= 2:
                    fs.add(category=Category.CONTRACT_CHEATING, analyser="authorship_consistency",
                           evidence_basis="possible_interpretation", severity="low",
                           title=f"{len(diffs)} measurable writing differences compared with '{prior.name}'",
                           detail="Measured features differ notably from the student's prior work: " + "; ".join(
                               f"{d['feature']}: submission {d['submission']} vs prior {d['prior_work']}"
                               for d in diffs) + f". Based on {cur['word_count']} and "
                               f"{authorship.profile(prior.text)['word_count']} words respectively; measures from short "
                               "texts are unreliable. Stylistic differences are not proof of authorship and commonly "
                               "arise from task type (e.g. a formal report versus a reflection), feedback or "
                               "development over time.",
                           evidence_refs=[_ref(prior, prior.text[:300])], metrics={"differences": diffs})
        elif categories & {Category.CONTRACT_CHEATING, Category.IMPERSONATION}:
            missing.append("No prior work by the student was supplied, so consistency with previous submissions "
                           "could not be examined. Upload earlier work as 'Student's prior work'.")

    # AI-use conditions vs declaration (case-level).
    analysers.append("ai_use_conditions")
    condition = case.assessment.ai_use_condition
    declaration_parts: list[str] = []
    for part in [case.student_ai_declaration] + [d.text for d in declarations]:
        normalised = " ".join((part or "").split())
        if normalised and not any(normalised in " ".join(p.split()) or " ".join(p.split()) in normalised
                                  for p in declaration_parts):
            declaration_parts.append(part.strip())
    declaration_text = "\n".join(declaration_parts)
    declaration = ai_use.classify_declaration(declaration_text)
    conflict = ai_use.condition_conflict(condition, declaration)
    decl_ref_doc = declarations[0] if declarations else None
    if conflict:
        fs.add(category=Category.UNAUTHORISED_AI, analyser="ai_use_conditions", evidence_basis="verified_observation",
               severity="significant", title="Declared AI use conflicts with the assessment's stated conditions",
               detail=conflict + " This is based on the student's own declaration and the conditions recorded for "
                                 "this assessment; the reviewer should confirm both are accurate and current.",
               evidence_refs=[_ref(decl_ref_doc, declaration_text[:500]) if decl_ref_doc else
                              {"evidence_file_id": None, "filename": "Case record: student AI declaration",
                               "excerpt": declaration_text[:500]}],
               metrics={"condition": condition, "declaration": declaration})
    elif condition in (AIUseCondition.LIMITED_WITH_ACK, AIUseCondition.PERMITTED_WITH_ACK) and \
            declaration["status"] == "absent" and Category.UNAUTHORISED_AI in categories:
        missing.append("The assessment permits AI use with acknowledgement, but no student AI-use declaration "
                       "has been recorded. Obtain the student's acknowledgement (if any) before drawing conclusions.")
    if declaration["status"] == "declared_none":
        artefact_findings = [f for f in fs.items if f.analyser == "ai_artefacts" and
                             f.category == Category.UNAUTHORISED_AI]
        if artefact_findings:
            fs.add(category=Category.UNAUTHORISED_AI, analyser="ai_use_conditions",
                   evidence_basis="possible_interpretation", severity="moderate",
                   title="Declaration of no AI use alongside AI-tool text artefacts",
                   detail="The student declared no AI use, while the submission contains AI/chat-tool text "
                          f"artefacts (see {', '.join(f.key for f in artefact_findings)}). This inconsistency may "
                          "warrant a conversation with the student; artefacts can also be introduced by copying "
                          "from sources that themselves contain AI output.",
                   evidence_refs=[{"evidence_file_id": decl_ref_doc.id if decl_ref_doc else None,
                                   "filename": decl_ref_doc.name if decl_ref_doc else
                                   "Case record: student AI declaration", "excerpt": declaration_text[:400]}])
    if condition == AIUseCondition.NOT_SPECIFIED and Category.UNAUTHORISED_AI in categories:
        missing.append("The assessment's AI-use conditions are not specified. Whether any AI use was "
                       "unauthorised cannot be assessed without the conditions communicated to students.")

    # Third-party similarity reports are quoted, not re-interpreted.
    for rep in reports:
        analysers.append("similarity_report")
        parsed = ai_use.parse_similarity_report(rep.text)
        if "reported_similarity_percent" in parsed:
            fs.add(category=Category.PLAGIARISM, analyser="similarity_report", evidence_basis="verified_observation",
                   severity="informational",
                   title=f"Uploaded similarity report states {parsed['reported_similarity_percent']}% similarity",
                   detail="This figure is quoted from the uploaded third-party report. Similarity percentages include "
                          "properly quoted and referenced material and must be interpreted by reviewing the "
                          "matched sources.",
                   evidence_refs=[_ref(rep, parsed["similarity_excerpt"])], metrics=parsed)
        if "reported_ai_indicator_percent" in parsed:
            fs.add(category=Category.UNAUTHORISED_AI, analyser="similarity_report",
                   evidence_basis="unsupported_assumption", severity="informational",
                   title="Uploaded report contains an AI-writing indicator score",
                   detail="The uploaded report includes an AI-writing indicator "
                          f"({parsed['reported_ai_indicator_percent']}%). AI-detection scores are not reliable "
                          "proof of authorship and should not be relied upon as evidence on their own.",
                   evidence_refs=[_ref(rep, parsed["ai_indicator_excerpt"])], metrics=parsed)

    # Educator-documented discussion with the student.
    discussion = authorship.discussion_indicators(case.student_discussion_notes)
    if discussion:
        fs.add(category=Category.CONTRACT_CHEATING, analyser="educator_discussion",
               evidence_basis="verified_observation", severity="moderate",
               title="Educator has documented difficulty explaining the work",
               detail="The educator's documented discussion notes record that the student had difficulty explaining "
                      "aspects of the submitted work. This is the educator's account and should be read with the "
                      "student's response.",
               evidence_refs=[{"evidence_file_id": None, "filename": "Case record: educator discussion notes",
                               "excerpt": d} for d in discussion])
    elif categories & {Category.CONTRACT_CHEATING, Category.IMPERSONATION, Category.UNAUTHORISED_AI}:
        missing.append("No record of a discussion with the student about their work has been documented. The "
                       "student's ability to explain their work is often an important part of the evidence.")
    if not case.educator_observations:
        missing.append("No educator observations have been recorded.")

    # Policy retrieval.
    cat_for_policy = list(dict.fromkeys(list(categories) + [f.category for f in fs.items]))
    seen: dict[int, dict] = {}
    for cat in cat_for_policy:
        for rc in retrieve(db, CATEGORY_QUERIES.get(cat, CATEGORY_QUERIES[Category.OTHER]), k=3):
            entry = seen.get(rc.chunk.id)
            if entry is None:
                entry = rc.citation(f"P{len(seen) + 1}")
                entry["contexts"] = []
                seen[rc.chunk.id] = entry
            entry["contexts"].append(cat)
    for ctx, query in PROCEDURAL_QUERIES:
        for rc in retrieve(db, query, k=2):
            entry = seen.get(rc.chunk.id)
            if entry is None:
                entry = rc.citation(f"P{len(seen) + 1}")
                entry["contexts"] = []
                seen[rc.chunk.id] = entry
            entry["contexts"].append(ctx)
    if not seen:
        limitations.append("No policy documents are available in the knowledge base, so no policy references "
                           "could be provided.")

    case_context = {
        "reference": case.reference,
        "unit_code": case.assessment.course.code,
        "unit_title": case.assessment.course.title,
        "assessment_name": case.assessment.name,
        "assessment_type": case.assessment.assessment_type,
        "ai_use_condition": condition,
        "ai_use_details": case.assessment.ai_use_details,
        "submission_date": case.submission_date.isoformat() if case.submission_date else None,
        "categories": list(categories),
        "category_labels": {c: CATEGORY_LABELS.get(c, c) for c in cat_for_policy},
        "educator_observations": case.educator_observations,
        "declaration_status": declaration["status"],
        "declared_tools": declaration["tools"],
        "student_name": student_name,
        "student_number": case.student.student_number,
    }
    return EngineResult(
        findings=fs.items,
        citations=list(seen.values()),
        evidence=evidence_meta,
        missing_information=list(dict.fromkeys(missing)),
        limitations=list(dict.fromkeys(limitations)),
        analysers_run=list(dict.fromkeys(analysers)),
        reference_checks=reference_checks,
        overlap_summary=overlap_summary,
        case_context=case_context,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
