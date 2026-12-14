"""Explicit response serialisers (keeps sensitive columns out of responses)."""

from app.domain import CATEGORY_LABELS, OUTCOME_LABELS, STAGE_LABELS, STATUS_LABELS
from app.models import (
    AIAnalysis,
    AuditLog,
    Case,
    CaseComment,
    CaseStatusHistory,
    EvidenceFile,
    PolicyDocument,
    Report,
    User,
)


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role_name,
            "department": u.department, "is_active": u.is_active,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "locked": bool(u.locked_until)}


def _ref(u: User | None) -> dict | None:
    return {"id": u.id, "full_name": u.full_name} if u else None


def case_summary(c: Case) -> dict:
    return {
        "id": c.id, "reference": c.reference, "status": c.status, "status_label": STATUS_LABELS.get(c.status),
        "stage": c.stage, "stage_label": STAGE_LABELS.get(c.stage),
        "student_number": c.student.student_number, "student_name": c.student.full_name,
        "unit_code": c.assessment.course.code, "assessment_name": c.assessment.name,
        "categories": c.category_values,
        "category_labels": [CATEGORY_LABELS.get(x, x) for x in c.category_values],
        "submission_date": c.submission_date.isoformat() if c.submission_date else None,
        "created_by": _ref(c.created_by), "assigned_officer": _ref(c.assigned_officer),
        "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat(),
        "submitted_at": c.submitted_at.isoformat() if c.submitted_at else None,
        "is_sample": c.is_sample,
    }


def case_detail(c: Case) -> dict:
    a = c.assessment
    other = next((x.other_description for x in c.categories if x.category == "other"), None)
    return {
        **case_summary(c),
        "student": {"student_number": c.student.student_number, "full_name": c.student.full_name,
                    "email": c.student.email, "program": c.student.program, "is_synthetic": c.student.is_synthetic},
        "assessment": {"unit_code": a.course.code, "unit_title": a.course.title, "name": a.name,
                       "assessment_type": a.assessment_type, "instructions": a.instructions,
                       "ai_use_condition": a.ai_use_condition, "ai_use_details": a.ai_use_details},
        "other_category_description": other,
        "educator_observations": c.educator_observations,
        "student_ai_declaration": c.student_ai_declaration,
        "student_discussion_notes": c.student_discussion_notes,
        "outcome": c.outcome, "outcome_label": OUTCOME_LABELS.get(c.outcome) if c.outcome else None,
        "outcome_rationale": c.outcome_rationale, "outcome_actions": c.outcome_actions,
        "decided_by": _ref(c.decided_by), "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "closed_at": c.closed_at.isoformat() if c.closed_at else None,
    }


def evidence_out(e: EvidenceFile, include_text: bool = False) -> dict:
    out = {
        "id": e.id, "case_id": e.case_id, "original_filename": e.original_filename, "mime_type": e.mime_type,
        "file_type": e.file_type, "size_bytes": e.size_bytes, "sha256": e.sha256, "evidence_role": e.evidence_role,
        "description": e.description, "processing_status": e.processing_status,
        "processing_error": e.processing_error, "uploaded_by": _ref(e.uploaded_by),
        "created_at": e.created_at.isoformat(),
        "word_count": e.extract.word_count if e.extract else None,
        "page_count": e.extract.page_count if e.extract else None,
        "extraction_method": e.extract.extraction_method if e.extract else None,
        "metadata": e.extract.doc_metadata if e.extract else {},
    }
    if include_text:
        out["text"] = e.extract.text if e.extract else ""
    return out


def analysis_out(a: AIAnalysis, full: bool = True) -> dict:
    out = {"id": a.id, "case_id": a.case_id, "status": a.status, "llm_provider": a.llm_provider,
           "llm_model": a.llm_model, "embedding_provider": a.embedding_provider, "error": a.error,
           "created_at": a.created_at.isoformat(),
           "started_at": a.started_at.isoformat() if a.started_at else None,
           "completed_at": a.completed_at.isoformat() if a.completed_at else None,
           "finding_count": len(a.findings)}
    if full:
        out["report"] = a.report
        out["policy_versions"] = a.policy_versions
        engine = a.engine_results or {}
        out["citations"] = engine.get("citations", [])
        out["reference_checks"] = engine.get("reference_checks", [])
        out["overlap_summary"] = engine.get("overlap_summary", [])
        out["analysers_run"] = engine.get("analysers_run", [])
        out["findings"] = [{"id": f.id, "key": f.finding_key, "category": f.category,
                            "category_label": CATEGORY_LABELS.get(f.category, f.category), "analyser": f.analyser,
                            "evidence_basis": f.evidence_basis, "title": f.title, "detail": f.detail,
                            "severity": f.severity, "evidence_refs": f.evidence_refs, "metrics": f.metrics}
                           for f in a.findings]
    return out


def comment_out(c: CaseComment) -> dict:
    return {"id": c.id, "body": c.body, "visibility": c.visibility, "author": _ref(c.author),
            "author_role": c.author.role_name, "created_at": c.created_at.isoformat()}


def history_out(h: CaseStatusHistory) -> dict:
    return {"id": h.id, "from_status": h.from_status, "to_status": h.to_status,
            "from_label": STATUS_LABELS.get(h.from_status) if h.from_status else None,
            "to_label": STATUS_LABELS.get(h.to_status), "changed_by": _ref(h.changed_by), "note": h.note,
            "created_at": h.created_at.isoformat()}


def audit_out(a: AuditLog) -> dict:
    return {"id": a.id, "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
            "case_id": a.case_id, "details": a.details, "ip_address": a.ip_address,
            "actor": _ref(a.actor), "created_at": a.created_at.isoformat()}


def report_out(r: Report) -> dict:
    return {"id": r.id, "case_id": r.case_id, "case_reference": r.case.reference, "analysis_id": r.analysis_id,
            "generated_by": _ref(r.generated_by), "size_bytes": r.size_bytes, "sha256": r.sha256,
            "created_at": r.created_at.isoformat()}


def policy_out(p: PolicyDocument) -> dict:
    return {"id": p.id, "title": p.title, "policy_code": p.policy_code, "document_type": p.document_type,
            "source_url": p.source_url, "version_label": p.version_label,
            "approval_date": p.approval_date.isoformat() if p.approval_date else None,
            "is_current": p.is_current, "supersedes_id": p.supersedes_id,
            "superseded_at": p.superseded_at.isoformat() if p.superseded_at else None,
            "original_filename": p.original_filename, "verification_status": p.verification_status,
            "status": p.status, "error": p.error, "chunk_count": p.chunk_count,
            "embedding_provider": p.embedding_provider, "created_at": p.created_at.isoformat()}
