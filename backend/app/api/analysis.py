from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import analysis_out, report_out
from app.audit import audit
from app.config import get_settings
from app.db import get_db
from app.deps import can_view_case, get_case_for_user, get_current_user
from app.domain import EDUCATOR_EDITABLE, AnalysisStatus, CaseStatus, RoleName
from app.models import AIAnalysis, Case, CaseComment, CaseStatusHistory, Report, User
from app.services.analysis.runner import run_analysis_job
from app.services.llm import active_provider
from app.services.reports import build_case_report
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["analysis", "reports"])


@router.post("/cases/{case_id}/analyses", status_code=202)
def start_analysis(case_id: int, request: Request, background: BackgroundTasks,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    allowed = (user.role_name == RoleName.OFFICER and case.status != CaseStatus.CLOSED) or \
        (user.role_name == RoleName.EDUCATOR and case.status in EDUCATOR_EDITABLE)
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Analysis cannot be run on this case at its current stage.")
    if not case.evidence:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Upload evidence before running an analysis.")
    running = db.scalar(select(AIAnalysis).where(AIAnalysis.case_id == case.id, AIAnalysis.status.in_(
        [AnalysisStatus.QUEUED.value, AnalysisStatus.RUNNING.value])))
    if running:
        raise HTTPException(status.HTTP_409_CONFLICT, "An analysis is already in progress for this case.")
    provider = active_provider()
    analysis = AIAnalysis(case_id=case.id, requested_by_id=user.id, llm_provider=provider.name,
                          llm_model=provider.model, embedding_provider=get_settings().embedding_provider)
    db.add(analysis)
    db.flush()
    audit(db, "analysis.requested", user, entity_type="analysis", entity_id=analysis.id, case_id=case.id,
          request=request, details={"provider": provider.name})
    db.commit()
    background.add_task(run_analysis_job, analysis.id)
    return analysis_out(analysis, full=False)


@router.get("/cases/{case_id}/analyses")
def list_analyses(case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    rows = db.scalars(select(AIAnalysis).where(AIAnalysis.case_id == case.id).order_by(AIAnalysis.id.desc())).all()
    return [analysis_out(a, full=False) for a in rows]


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    analysis = db.get(AIAnalysis, analysis_id)
    if not analysis or not can_view_case(user, db.get(Case, analysis.case_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis not found.")
    return analysis_out(analysis)


@router.post("/cases/{case_id}/reports", status_code=201)
def generate_report(case_id: int, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    analysis = db.scalar(select(AIAnalysis).where(AIAnalysis.case_id == case.id,
                                                  AIAnalysis.status == AnalysisStatus.COMPLETED.value)
                         .order_by(AIAnalysis.id.desc()))
    comments_q = select(CaseComment).where(CaseComment.case_id == case.id).order_by(CaseComment.created_at)
    if user.role_name != RoleName.OFFICER:
        comments_q = comments_q.where(CaseComment.visibility == "shared")
    comments = db.scalars(comments_q).all()
    history = db.scalars(select(CaseStatusHistory).where(CaseStatusHistory.case_id == case.id)
                         .order_by(CaseStatusHistory.created_at)).all()
    pdf = build_case_report(case, analysis, list(comments), list(history), user.full_name)
    stored, sha = get_storage().save("reports", pdf, ".pdf")
    report = Report(case_id=case.id, analysis_id=analysis.id if analysis else None, generated_by_id=user.id,
                    stored_filename=stored, sha256=sha, size_bytes=len(pdf))
    db.add(report)
    db.flush()
    audit(db, "report.generated", user, entity_type="report", entity_id=report.id, case_id=case.id, request=request)
    db.commit()
    return report_out(db.get(Report, report.id))


@router.get("/reports")
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db), case_id: int | None = None):
    stmt = select(Report).join(Case)
    if user.role_name == RoleName.EDUCATOR:
        # Officer-generated reports may contain officer-only comments, so educators see only their own.
        stmt = stmt.where(Case.created_by_id == user.id, Report.generated_by_id == user.id)
    elif user.role_name == RoleName.OFFICER:
        stmt = stmt.where(Case.status != CaseStatus.DRAFT.value)
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrators do not have access to case reports.")
    if case_id:
        stmt = stmt.where(Report.case_id == case_id)
    return [report_out(r) for r in db.scalars(stmt.order_by(Report.created_at.desc()).limit(300)).all()]


@router.get("/reports/{report_id}/download")
def download_report(report_id: int, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    report = db.get(Report, report_id)
    if not report or not can_view_case(user, report.case) or \
            (user.role_name == RoleName.EDUCATOR and report.generated_by_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    try:
        data = get_storage().read("reports", report.stored_filename)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_410_GONE, "The report file is no longer available.") from exc
    audit(db, "report.downloaded", user, entity_type="report", entity_id=report.id, case_id=report.case_id,
          request=request)
    db.commit()
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{report.case.reference}-report-{report.id}.pdf"',
        "Cache-Control": "no-store"})
