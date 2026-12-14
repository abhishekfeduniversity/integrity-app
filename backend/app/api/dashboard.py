from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.cases import _visible_cases
from app.api.serializers import case_summary
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, require_roles
from app.domain import (
    AI_CONDITION_LABELS,
    CATEGORY_LABELS,
    EVIDENCE_ROLE_LABELS,
    OUTCOME_LABELS,
    STAGE_LABELS,
    STATUS_LABELS,
    CaseStatus,
    RoleName,
)
from app.models import (
    AIAnalysis,
    Assessment,
    AuditLog,
    Case,
    CaseCategory,
    ChatMessage,
    Course,
    PolicyDocument,
    User,
)
from app.services.llm import active_provider

router = APIRouter(prefix="/api", tags=["dashboard"])

QUIET_ACTIONS = ("case.viewed", "evidence.viewed", "evidence.downloaded", "report.downloaded")
MIN_CELL = 5  # aggregate cells below this size are suppressed to reduce re-identification risk


@router.get("/meta")
def meta():
    s = get_settings()
    p = active_provider()
    return {
        "statuses": STATUS_LABELS, "stages": STAGE_LABELS, "categories": CATEGORY_LABELS,
        "evidence_roles": EVIDENCE_ROLE_LABELS, "ai_conditions": AI_CONDITION_LABELS, "outcomes": OUTCOME_LABELS,
        "assessment_types": ["Essay", "Report", "Case study", "Literature review", "Reflective journal",
                             "Online quiz", "Examination", "Test", "Presentation", "Project", "Lab report",
                             "Code / programming assignment", "Portfolio", "Thesis / dissertation", "Other"],
        "ai_provider": {"name": p.name, "model": p.model, "external": p.external, "reason": p.reason},
        "embedding_provider": s.embedding_provider,
        "demo_mode": s.demo_mode,
        "max_upload_mb": s.max_upload_mb,
    }


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role_name == RoleName.ADMIN:
        return {"role": "admin", **_admin_overview(db)}
    base = _visible_cases(user)
    ids = base.with_only_columns(Case.id)
    by_status = dict(db.execute(select(Case.status, func.count()).where(Case.id.in_(ids)).group_by(Case.status)).all())
    by_cat = dict(db.execute(select(CaseCategory.category, func.count()).where(CaseCategory.case_id.in_(ids))
                             .group_by(CaseCategory.category)).all())
    recent = db.scalars(base.order_by(Case.updated_at.desc()).limit(6)).unique().all()
    activity = db.scalars(select(AuditLog).where(AuditLog.case_id.in_(ids), AuditLog.action.notin_(QUIET_ACTIONS))
                          .order_by(AuditLog.created_at.desc()).limit(10)).all()
    refs = dict(db.execute(select(Case.id, Case.reference).where(Case.id.in_({a.case_id for a in activity}))).all())
    total = sum(by_status.values())
    s = lambda *st: sum(by_status.get(x.value, 0) for x in st)  # noqa: E731
    cards = {
        "total": total if user.role_name == RoleName.OFFICER else total - s(CaseStatus.DRAFT),
        "awaiting_review": s(CaseStatus.SUBMITTED, CaseStatus.AWAITING_REVIEW),
        "under_investigation": s(CaseStatus.UNDER_INVESTIGATION, CaseStatus.REFERRED),
        "info_required": s(CaseStatus.INFO_REQUIRED),
        "resolved": s(CaseStatus.RESOLVED, CaseStatus.CLOSED),
        "drafts": s(CaseStatus.DRAFT),
    }
    if user.role_name == RoleName.OFFICER:
        cards["assigned_to_me"] = db.scalar(select(func.count()).where(
            Case.assigned_officer_id == user.id, Case.status.notin_([CaseStatus.CLOSED.value, CaseStatus.RESOLVED.value])))
        cards["unassigned"] = db.scalar(select(func.count()).where(
            Case.assigned_officer_id.is_(None), Case.status != CaseStatus.DRAFT.value))
    return {
        "role": user.role_name,
        "cards": cards,
        "status_distribution": [{"status": k, "label": STATUS_LABELS[CaseStatus(k)], "count": v}
                                for k, v in by_status.items()],
        "category_distribution": [{"category": k, "label": CATEGORY_LABELS.get(k, k), "count": v}
                                  for k, v in sorted(by_cat.items(), key=lambda x: -x[1])],
        "recent_cases": [case_summary(c) for c in recent],
        "recent_activity": [{"id": a.id, "action": a.action, "case_id": a.case_id,
                             "case_reference": refs.get(a.case_id), "actor": a.actor.full_name if a.actor else "System",
                             "created_at": a.created_at.isoformat()} for a in activity],
        "has_sample_data": db.scalar(select(func.count()).where(Case.id.in_(ids), Case.is_sample.is_(True))) > 0,
    }


def _admin_overview(db: Session) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=30)
    return {
        "cards": {
            "users": db.scalar(select(func.count(User.id))),
            "active_users_30d": db.scalar(select(func.count(func.distinct(AuditLog.actor_id))).where(
                AuditLog.action == "auth.login", AuditLog.created_at >= since)),
            "total_cases": db.scalar(select(func.count(Case.id))),
            "analyses_30d": db.scalar(select(func.count(AIAnalysis.id)).where(AIAnalysis.created_at >= since)),
            "assistant_questions_30d": db.scalar(select(func.count(ChatMessage.id)).where(
                ChatMessage.role == "user", ChatMessage.created_at >= since)),
            "policies_current": db.scalar(select(func.count(PolicyDocument.id)).where(
                PolicyDocument.is_current.is_(True))),
        },
        "recent_activity": [{"id": a.id, "action": a.action, "actor": a.actor.full_name if a.actor else "System",
                             "created_at": a.created_at.isoformat(), "case_id": None, "case_reference": None}
                            for a in db.scalars(select(AuditLog).where(AuditLog.action.notlike("case.viewed"))
                                                .order_by(AuditLog.created_at.desc()).limit(10)).all()],
    }


def _suppress(rows: list[dict]) -> list[dict]:
    return [{**r, "count": r["count"] if r["count"] >= MIN_CELL else None, "suppressed": r["count"] < MIN_CELL}
            for r in rows]


@router.get("/analytics")
def analytics(user: User = Depends(require_roles(RoleName.ADMIN, RoleName.OFFICER)), db: Session = Depends(get_db)):
    """Aggregate, de-identified statistics. Drafts are excluded (they are not yet reported concerns)."""
    reported = select(Case.id).where(Case.status != CaseStatus.DRAFT.value)
    total = db.scalar(select(func.count()).select_from(reported.subquery()))
    by_cat = db.execute(select(CaseCategory.category, func.count()).where(CaseCategory.case_id.in_(reported))
                        .group_by(CaseCategory.category)).all()
    by_unit = db.execute(select(Course.code, func.count(Case.id)).join(Assessment, Assessment.course_id == Course.id)
                         .join(Case, Case.assessment_id == Assessment.id).where(Case.id.in_(reported))
                         .group_by(Course.code).order_by(func.count(Case.id).desc()).limit(15)).all()
    by_status = db.execute(select(Case.status, func.count()).where(Case.id.in_(reported)).group_by(Case.status)).all()
    by_outcome = db.execute(select(Case.outcome, func.count()).where(Case.outcome.is_not(None))
                            .group_by(Case.outcome)).all()
    months = Counter()
    for (ts,) in db.execute(select(Case.submitted_at).where(Case.submitted_at.is_not(None))).all():
        months[ts.strftime("%Y-%m")] += 1
    now = datetime.now(timezone.utc)
    trend = []
    for i in range(11, -1, -1):
        y, m = now.year, now.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        key = f"{y}-{m:02d}"
        trend.append({"month": key, "count": months.get(key, 0)})
    durations = [(d - s).total_seconds() / 86400 for s, d in db.execute(
        select(Case.submitted_at, Case.decided_at).where(Case.submitted_at.is_not(None),
                                                         Case.decided_at.is_not(None))).all() if d >= s]
    return {
        "total_cases": total,
        "min_cell_size": MIN_CELL,
        "by_category": _suppress([{"key": k, "label": CATEGORY_LABELS.get(k, k), "count": v} for k, v in by_cat]),
        "by_unit": _suppress([{"key": k, "label": k, "count": v} for k, v in by_unit]),
        "by_status": [{"key": k, "label": STATUS_LABELS[CaseStatus(k)], "count": v} for k, v in by_status],
        "by_outcome": _suppress([{"key": k, "label": OUTCOME_LABELS.get(k, k), "count": v} for k, v in by_outcome]),
        "monthly_trend": trend,
        "processing_time": {
            "available": len(durations) >= MIN_CELL, "sample_size": len(durations),
            "average_days": round(sum(durations) / len(durations), 1) if len(durations) >= MIN_CELL else None,
            "note": None if len(durations) >= MIN_CELL else
            f"At least {MIN_CELL} decided cases are needed before an average processing time is shown.",
        },
    }
