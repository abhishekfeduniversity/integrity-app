from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.serializers import audit_out, case_detail, case_summary, comment_out, history_out
from app.audit import audit
from app.db import get_db
from app.deps import get_case_for_user, get_current_user, require_roles
from app.domain import (
    EDUCATOR_EDITABLE,
    OFFICER_TRANSITIONS,
    STATUS_LABELS,
    CaseStatus,
    Category,
    Outcome,
    RoleName,
)
from app.models import (
    Assessment,
    AuditLog,
    Case,
    CaseCategory,
    CaseComment,
    CaseStatusHistory,
    Course,
    Student,
    User,
)
from app.schemas import AssignRequest, CaseInput, CaseUpdate, CommentCreate, DecisionRequest, StatusChange
from app.services.app_settings import get_value

router = APIRouter(prefix="/api/cases", tags=["cases"])

SORTS = {
    "updated_desc": Case.updated_at.desc(),
    "updated_asc": Case.updated_at.asc(),
    "created_desc": Case.created_at.desc(),
    "submission_desc": Case.submission_date.desc().nullslast(),
    "reference_asc": Case.reference.asc(),
}


def _visible_cases(user: User):
    q = select(Case)
    if user.role_name == RoleName.EDUCATOR:
        return q.where(Case.created_by_id == user.id)
    if user.role_name == RoleName.OFFICER:
        return q.where(Case.status != CaseStatus.DRAFT.value)
    return q.where(False)


def _apply_input(db: Session, case: Case, body: CaseInput) -> None:
    student = db.scalar(select(Student).where(Student.student_number == body.student_number))
    if not student:
        student = Student(student_number=body.student_number, full_name=body.student_name)
        db.add(student)
    student.full_name = body.student_name
    student.email = body.student_email or student.email
    student.program = body.program or student.program

    course = db.scalar(select(Course).where(Course.code == body.unit_code))
    if not course:
        course = Course(code=body.unit_code)
        db.add(course)
    if body.unit_title:
        course.title = body.unit_title
    db.flush()

    assessment = db.scalar(select(Assessment).where(Assessment.course_id == course.id,
                                                    Assessment.name == body.assessment_name))
    if not assessment:
        assessment = Assessment(course_id=course.id, name=body.assessment_name, assessment_type=body.assessment_type)
        db.add(assessment)
    assessment.assessment_type = body.assessment_type
    assessment.instructions = body.assessment_instructions
    assessment.ai_use_condition = body.ai_use_condition.value
    assessment.ai_use_details = body.ai_use_details
    db.flush()

    case.student_id = student.id
    case.assessment_id = assessment.id
    case.submission_date = body.submission_date
    case.educator_observations = body.educator_observations
    case.student_ai_declaration = body.student_ai_declaration
    case.student_discussion_notes = body.student_discussion_notes
    wanted = list(dict.fromkeys(c.value for c in body.categories))
    case.categories[:] = [c for c in case.categories if c.category in wanted]
    existing = {c.category for c in case.categories}
    for cat in wanted:
        if cat not in existing:
            case.categories.append(CaseCategory(category=cat))
    for c in case.categories:
        c.other_description = body.other_category_description if c.category == Category.OTHER else None


def _record_status(db: Session, case: Case, to: CaseStatus, user: User, note: str | None) -> None:
    db.add(CaseStatusHistory(case_id=case.id, from_status=case.status, to_status=to.value, changed_by_id=user.id,
                             note=note))
    case.status = to.value
    case.updated_at = datetime.now(timezone.utc)


@router.get("")
def list_cases(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100),
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    category: Category | None = None,
    unit: str | None = Query(default=None, max_length=20),
    assigned_to_me: bool = False,
    sort: str = "updated_desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    stmt = _visible_cases(user).join(Student).join(Assessment).join(Course)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Case.reference.ilike(like), Student.student_number.ilike(like),
                              Student.full_name.ilike(like), Course.code.ilike(like), Assessment.name.ilike(like)))
    if status_filter:
        stmt = stmt.where(Case.status == status_filter.value)
    if category:
        stmt = stmt.where(Case.categories.any(CaseCategory.category == category.value))
    if unit:
        stmt = stmt.where(Course.code == unit.upper())
    if assigned_to_me:
        stmt = stmt.where(Case.assigned_officer_id == user.id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(SORTS.get(sort, SORTS["updated_desc"]))
                      .offset((page - 1) * page_size).limit(page_size)).unique().all()
    units = db.scalars(select(Course.code).join(Assessment).join(Case)
                       .where(Case.id.in_(_visible_cases(user).with_only_columns(Case.id))).distinct()).all()
    return {"items": [case_summary(c) for c in rows], "total": total, "page": page, "page_size": page_size,
            "units": sorted(units)}


@router.post("", status_code=201)
def create_case(body: CaseInput, request: Request, user: User = Depends(require_roles(RoleName.EDUCATOR)),
                db: Session = Depends(get_db)):
    case = Case(reference="pending", created_by_id=user.id, status=CaseStatus.DRAFT.value)
    _apply_input(db, case, body)
    db.add(case)
    db.flush()
    prefix = get_value(db, "case_reference_prefix") or "AIC"
    case.reference = f"{prefix}-{datetime.now(timezone.utc):%Y}-{case.id:05d}"
    db.add(CaseStatusHistory(case_id=case.id, from_status=None, to_status=CaseStatus.DRAFT.value,
                             changed_by_id=user.id, note="Draft created"))
    audit(db, "case.created", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request)
    db.commit()
    return case_detail(db.get(Case, case.id))


@router.get("/{case_id}")
def get_case(case_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    audit(db, "case.viewed", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request)
    db.commit()
    detail = case_detail(case)
    detail["permissions"] = _permissions(user, case)
    return detail


def _permissions(user: User, case: Case) -> dict:
    is_author = user.role_name == RoleName.EDUCATOR and case.created_by_id == user.id
    is_officer = user.role_name == RoleName.OFFICER
    editable = is_author and case.status in EDUCATOR_EDITABLE
    return {
        "edit": editable,
        "delete": is_author and case.status == CaseStatus.DRAFT,
        "submit": editable,
        "upload_evidence": editable or (is_officer and case.status != CaseStatus.CLOSED),
        "run_analysis": (editable or is_officer) and case.status != CaseStatus.CLOSED,
        "change_status": is_officer,
        "allowed_transitions": sorted(s.value for s in OFFICER_TRANSITIONS.get(CaseStatus(case.status), set()))
        if is_officer else [],
        "assign": is_officer and case.status != CaseStatus.CLOSED,
        "record_decision": is_officer and case.status not in (CaseStatus.CLOSED,),
        "comment": True,
        "view_officer_comments": is_officer,
        "generate_report": True,
    }


@router.patch("/{case_id}")
def update_case(case_id: int, body: CaseUpdate, request: Request, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    if not _permissions(user, case)["edit"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This case can no longer be edited by you.")
    _apply_input(db, case, body)
    case.updated_at = datetime.now(timezone.utc)
    audit(db, "case.updated", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request)
    db.commit()
    return case_detail(db.get(Case, case.id))


@router.delete("/{case_id}", status_code=204)
def delete_case(case_id: int, request: Request, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    from app.services.storage import get_storage

    case = get_case_for_user(case_id, user, db)
    if not _permissions(user, case)["delete"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only draft cases can be deleted by their author.")
    storage = get_storage()
    for e in case.evidence:
        storage.delete("evidence", e.stored_filename)
    audit(db, "case.deleted", user, entity_type="case", entity_id=case.id, details={"reference": case.reference},
          request=request)
    db.delete(case)
    db.commit()


@router.post("/{case_id}/submit")
def submit_case(case_id: int, request: Request, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    if not _permissions(user, case)["submit"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This case cannot be submitted in its current state.")
    problems = []
    if not case.categories:
        problems.append("Select at least one concern category.")
    if not (case.educator_observations or "").strip():
        problems.append("Describe your observations.")
    if not case.evidence:
        problems.append("Upload at least one supporting evidence file.")
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(problems))
    resubmission = case.status == CaseStatus.INFO_REQUIRED
    _record_status(db, case, CaseStatus.SUBMITTED, user,
                   "Additional information provided by educator" if resubmission else "Submitted for review")
    case.submitted_at = case.submitted_at or datetime.now(timezone.utc)
    audit(db, "case.submitted", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request,
          details={"resubmission": resubmission})
    db.commit()
    return case_detail(case)


@router.post("/{case_id}/status")
def change_status(case_id: int, body: StatusChange, request: Request,
                  user: User = Depends(require_roles(RoleName.OFFICER)), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    current = CaseStatus(case.status)
    if body.status not in OFFICER_TRANSITIONS.get(current, set()):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Cannot move a case from '{STATUS_LABELS[current]}' to '{STATUS_LABELS[body.status]}'.")
    if body.status == CaseStatus.RESOLVED and not case.outcome:
        raise HTTPException(status.HTTP_409_CONFLICT, "Record the authorised outcome before resolving the case.")
    if body.status == CaseStatus.INFO_REQUIRED and not (body.note or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Describe the additional information required.")
    if current == CaseStatus.RESOLVED and body.status == CaseStatus.UNDER_INVESTIGATION:
        case.outcome = case.outcome_rationale = case.outcome_actions = None
        case.decided_by_id = case.decided_at = None
    _record_status(db, case, body.status, user, body.note)
    if body.status == CaseStatus.CLOSED:
        case.closed_at = datetime.now(timezone.utc)
    if body.note and body.status == CaseStatus.INFO_REQUIRED:
        db.add(CaseComment(case_id=case.id, author_id=user.id, visibility="shared",
                           body=f"Additional information requested: {body.note}"))
    if not case.assigned_officer_id:
        case.assigned_officer_id = user.id
    audit(db, "case.status_changed", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request,
          details={"from": current.value, "to": body.status.value})
    db.commit()
    return case_detail(case)


@router.post("/{case_id}/assign")
def assign_case(case_id: int, body: AssignRequest, request: Request,
                user: User = Depends(require_roles(RoleName.OFFICER)), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    if body.officer_id is not None:
        officer = db.get(User, body.officer_id)
        if not officer or officer.role_name != RoleName.OFFICER or not officer.is_active:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Select an active integrity officer.")
    case.assigned_officer_id = body.officer_id
    case.updated_at = datetime.now(timezone.utc)
    audit(db, "case.assigned", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request,
          details={"officer_id": body.officer_id})
    db.commit()
    return case_detail(db.get(Case, case.id))


@router.post("/{case_id}/decision")
def record_decision(case_id: int, body: DecisionRequest, request: Request,
                    user: User = Depends(require_roles(RoleName.OFFICER)), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    if case.status in (CaseStatus.CLOSED, CaseStatus.SUBMITTED):
        raise HTTPException(status.HTTP_409_CONFLICT, "A decision can only be recorded once the case is under "
                                                      "review, and before it is closed.")
    case.outcome = body.outcome.value
    case.outcome_rationale = body.rationale
    case.outcome_actions = body.actions
    case.decided_by_id = user.id
    case.decided_at = datetime.now(timezone.utc)
    if case.status != CaseStatus.RESOLVED:
        _record_status(db, case, CaseStatus.RESOLVED, user, f"Authorised outcome recorded: {body.outcome.value}")
    audit(db, "case.decision_recorded", user, entity_type="case", entity_id=case.id, case_id=case.id,
          request=request, details={"outcome": body.outcome.value,
                                    "finding": body.outcome == Outcome.BREACH_SUBSTANTIATED})
    db.commit()
    return case_detail(db.get(Case, case.id))


@router.get("/{case_id}/comments")
def list_comments(case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    stmt = select(CaseComment).where(CaseComment.case_id == case.id).order_by(CaseComment.created_at)
    if user.role_name != RoleName.OFFICER:
        stmt = stmt.where(CaseComment.visibility == "shared")
    return [comment_out(c) for c in db.scalars(stmt).all()]


@router.post("/{case_id}/comments", status_code=201)
def add_comment(case_id: int, body: CommentCreate, request: Request, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    visibility = body.visibility if user.role_name == RoleName.OFFICER else "shared"
    comment = CaseComment(case_id=case.id, author_id=user.id, body=body.body.strip(), visibility=visibility)
    db.add(comment)
    case.updated_at = datetime.now(timezone.utc)
    audit(db, "case.comment_added", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request,
          details={"visibility": visibility})
    db.commit()
    return comment_out(db.get(CaseComment, comment.id))


@router.get("/{case_id}/history")
def case_history(case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    statuses = db.scalars(select(CaseStatusHistory).where(CaseStatusHistory.case_id == case.id)
                          .order_by(CaseStatusHistory.created_at)).all()
    activity = db.scalars(select(AuditLog).where(AuditLog.case_id == case.id, AuditLog.action != "case.viewed")
                          .order_by(AuditLog.created_at.desc()).limit(200)).all()
    return {"status_history": [history_out(h) for h in statuses], "activity": [audit_out(a) for a in activity]}
