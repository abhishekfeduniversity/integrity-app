"""Domain vocabularies shared by the models, API validation and the analysis engine."""

from enum import StrEnum


class RoleName(StrEnum):
    EDUCATOR = "educator"
    OFFICER = "integrity_officer"
    ADMIN = "admin"


class CaseStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    AWAITING_REVIEW = "awaiting_review"
    INFO_REQUIRED = "additional_information_required"
    UNDER_INVESTIGATION = "under_investigation"
    REFERRED = "referred"
    RESOLVED = "resolved"
    CLOSED = "closed"


STATUS_LABELS = {
    CaseStatus.DRAFT: "Draft",
    CaseStatus.SUBMITTED: "Submitted",
    CaseStatus.AWAITING_REVIEW: "Awaiting Review",
    CaseStatus.INFO_REQUIRED: "Additional Information Required",
    CaseStatus.UNDER_INVESTIGATION: "Under Investigation",
    CaseStatus.REFERRED: "Referred",
    CaseStatus.RESOLVED: "Resolved",
    CaseStatus.CLOSED: "Closed",
}

# Officer-controlled transitions. Educators may only submit drafts / respond to information requests.
OFFICER_TRANSITIONS: dict[CaseStatus, set[CaseStatus]] = {
    CaseStatus.SUBMITTED: {CaseStatus.AWAITING_REVIEW, CaseStatus.INFO_REQUIRED, CaseStatus.UNDER_INVESTIGATION,
                           CaseStatus.REFERRED, CaseStatus.RESOLVED},
    CaseStatus.AWAITING_REVIEW: {CaseStatus.INFO_REQUIRED, CaseStatus.UNDER_INVESTIGATION, CaseStatus.REFERRED,
                                 CaseStatus.RESOLVED},
    CaseStatus.INFO_REQUIRED: {CaseStatus.AWAITING_REVIEW, CaseStatus.UNDER_INVESTIGATION, CaseStatus.RESOLVED},
    CaseStatus.UNDER_INVESTIGATION: {CaseStatus.INFO_REQUIRED, CaseStatus.REFERRED, CaseStatus.RESOLVED},
    CaseStatus.REFERRED: {CaseStatus.UNDER_INVESTIGATION, CaseStatus.RESOLVED},
    CaseStatus.RESOLVED: {CaseStatus.CLOSED, CaseStatus.UNDER_INVESTIGATION},
    CaseStatus.CLOSED: set(),
}

EDUCATOR_EDITABLE = {CaseStatus.DRAFT, CaseStatus.INFO_REQUIRED}


class CaseStage(StrEnum):
    """The procedural stage, kept distinct from workflow status so that concerns, allegations,
    investigations and findings are never conflated."""

    POTENTIAL_CONCERN = "potential_concern"
    ALLEGATION_UNDER_REVIEW = "allegation_under_review"
    FORMAL_INVESTIGATION = "formal_investigation"
    FINDING_RECORDED = "finding_recorded"
    NO_FINDING = "no_finding"


STAGE_LABELS = {
    CaseStage.POTENTIAL_CONCERN: "Potential concern (not yet reported)",
    CaseStage.ALLEGATION_UNDER_REVIEW: "Allegation submitted for review",
    CaseStage.FORMAL_INVESTIGATION: "Formal investigation",
    CaseStage.FINDING_RECORDED: "Confirmed finding of misconduct (authorised decision)",
    CaseStage.NO_FINDING: "Closed without a finding of misconduct",
}


class Outcome(StrEnum):
    """Outcome *types* only. Sanctions/penalties are never suggested by the system; the authorised
    decision-maker records them in free text under the applicable procedure."""

    BREACH_SUBSTANTIATED = "breach_substantiated"
    NO_BREACH = "no_breach"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REFERRED_OTHER_PROCESS = "referred_other_process"
    WITHDRAWN = "withdrawn"


OUTCOME_LABELS = {
    Outcome.BREACH_SUBSTANTIATED: "Breach substantiated (finding of misconduct)",
    Outcome.NO_BREACH: "No breach found",
    Outcome.INSUFFICIENT_EVIDENCE: "Insufficient evidence to proceed",
    Outcome.REFERRED_OTHER_PROCESS: "Referred to another University process",
    Outcome.WITHDRAWN: "Concern withdrawn",
}


def case_stage(status: str, outcome: str | None) -> CaseStage:
    if status == CaseStatus.DRAFT:
        return CaseStage.POTENTIAL_CONCERN
    if status in (CaseStatus.RESOLVED, CaseStatus.CLOSED):
        if outcome == Outcome.BREACH_SUBSTANTIATED:
            return CaseStage.FINDING_RECORDED
        return CaseStage.NO_FINDING
    if status in (CaseStatus.UNDER_INVESTIGATION, CaseStatus.REFERRED):
        return CaseStage.FORMAL_INVESTIGATION
    return CaseStage.ALLEGATION_UNDER_REVIEW


class Category(StrEnum):
    PLAGIARISM = "plagiarism"
    UNAUTHORISED_AI = "unauthorised_ai"
    CONTRACT_CHEATING = "contract_cheating"
    COLLUSION = "collusion"
    FABRICATION = "fabrication"
    EXAM_CHEATING = "exam_cheating"
    DUPLICATE_SUBMISSION = "duplicate_submission"
    IMPERSONATION = "impersonation"
    ACADEMIC_FRAUD = "academic_fraud"
    PARAPHRASING_SOFTWARE = "paraphrasing_software"
    OTHER = "other"


CATEGORY_LABELS = {
    Category.PLAGIARISM: "Plagiarism",
    Category.UNAUTHORISED_AI: "Unauthorised AI use",
    Category.CONTRACT_CHEATING: "Contract cheating",
    Category.COLLUSION: "Collusion",
    Category.FABRICATION: "Fabrication / falsification",
    Category.EXAM_CHEATING: "Examination / test cheating",
    Category.DUPLICATE_SUBMISSION: "Duplicate submission",
    Category.IMPERSONATION: "Impersonation",
    Category.ACADEMIC_FRAUD: "Academic fraud",
    Category.PARAPHRASING_SOFTWARE: "Unauthorised paraphrasing software",
    Category.OTHER: "Other",
}


class AIUseCondition(StrEnum):
    NOT_PERMITTED = "not_permitted"
    LIMITED_WITH_ACK = "limited_with_acknowledgement"
    PERMITTED_WITH_ACK = "permitted_with_acknowledgement"
    UNRESTRICTED = "unrestricted"
    NOT_SPECIFIED = "not_specified"


AI_CONDITION_LABELS = {
    AIUseCondition.NOT_PERMITTED: "No generative AI use permitted",
    AIUseCondition.LIMITED_WITH_ACK: "Limited AI use for specified tasks, with acknowledgement",
    AIUseCondition.PERMITTED_WITH_ACK: "AI use permitted with acknowledgement",
    AIUseCondition.UNRESTRICTED: "AI use unrestricted",
    AIUseCondition.NOT_SPECIFIED: "Not specified in assessment instructions",
}


class EvidenceRole(StrEnum):
    SUBMISSION = "student_submission"
    COMPARISON_SOURCE = "comparison_source"
    PEER_SUBMISSION = "peer_submission"
    PRIOR_WORK = "prior_work"
    SIMILARITY_REPORT = "similarity_report"
    INSTRUCTIONS = "assessment_instructions"
    AI_DECLARATION = "ai_declaration"
    OTHER = "other"


EVIDENCE_ROLE_LABELS = {
    EvidenceRole.SUBMISSION: "Student submission",
    EvidenceRole.COMPARISON_SOURCE: "Comparison source document",
    EvidenceRole.PEER_SUBMISSION: "Another student's submission (collusion check)",
    EvidenceRole.PRIOR_WORK: "Student's prior work",
    EvidenceRole.SIMILARITY_REPORT: "Similarity report (e.g. Turnitin)",
    EvidenceRole.INSTRUCTIONS: "Assessment instructions",
    EvidenceRole.AI_DECLARATION: "Student AI-use declaration",
    EvidenceRole.OTHER: "Other supporting evidence",
}


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    NO_TEXT = "no_text"
    FAILED = "failed"


class AnalysisStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
