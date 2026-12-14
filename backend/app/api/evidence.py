from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import evidence_out
from app.audit import audit
from app.config import get_settings
from app.db import get_db
from app.deps import can_view_case, get_case_for_user, get_current_user
from app.domain import CaseStatus, EvidenceRole, ProcessingStatus, RoleName
from app.models import Case, EvidenceExtract, EvidenceFile, User
from app.schemas import EvidenceUpdate
from app.services.app_settings import get_value
from app.services.extraction import FileValidationError, extract_text, validate_upload, word_count
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["evidence"])


def _can_modify(user: User, case: Case) -> bool:
    if user.role_name == RoleName.EDUCATOR:
        return case.created_by_id == user.id and case.status in (CaseStatus.DRAFT, CaseStatus.INFO_REQUIRED)
    return user.role_name == RoleName.OFFICER and case.status != CaseStatus.CLOSED


def _safe_filename(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in name if ch.isalnum() or ch in " ._-()")[:200].strip()
    return cleaned or "upload"


def process_evidence(db: Session, ev: EvidenceFile, data: bytes) -> None:
    ev.processing_status = ProcessingStatus.PROCESSING.value
    try:
        extraction = extract_text(ev.file_type, data)
        ev.extract = EvidenceExtract(text=extraction.text, char_count=len(extraction.text),
                                     word_count=word_count(extraction.text), page_count=extraction.page_count,
                                     doc_metadata=extraction.metadata, extraction_method=extraction.method)
        ev.processing_status = (ProcessingStatus.EXTRACTED if extraction.text.strip() else ProcessingStatus.NO_TEXT).value
        ev.processing_error = None if extraction.text.strip() else (
            "Image stored for visual review (OCR not configured)." if ev.file_type == "image"
            else "No extractable text (the document may be scanned).")
    except Exception as exc:  # noqa: BLE001
        ev.processing_status = ProcessingStatus.FAILED.value
        ev.processing_error = f"Text extraction failed ({type(exc).__name__})."


@router.post("/cases/{case_id}/evidence", status_code=201)
async def upload_evidence(
    case_id: int,
    request: Request,
    file: UploadFile = File(...),
    evidence_role: EvidenceRole = Form(EvidenceRole.OTHER),
    description: str | None = Form(default=None, max_length=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = get_case_for_user(case_id, user, db)
    if not _can_modify(user, case):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Evidence cannot be added to this case at its current stage.")
    max_mb = int(get_value(db, "max_upload_mb") or get_settings().max_upload_mb)
    data = await file.read(max_mb * 1024 * 1024 + 1)
    filename = _safe_filename(file.filename or "upload")
    try:
        validated = validate_upload(filename, data, max_mb * 1024 * 1024)
    except FileValidationError as exc:
        audit(db, "evidence.rejected", user, entity_type="case", entity_id=case.id, case_id=case.id, request=request,
              details={"reason": str(exc)})
        db.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    stored, sha = get_storage().save("evidence", data, validated.extension)
    ev = EvidenceFile(case_id=case.id, uploaded_by_id=user.id, original_filename=filename, stored_filename=stored,
                      mime_type=validated.mime_type, file_type=validated.file_type, size_bytes=len(data), sha256=sha,
                      evidence_role=evidence_role.value, description=(description or "").strip() or None)
    db.add(ev)
    db.flush()
    duplicate = db.scalar(select(EvidenceFile.id).where(EvidenceFile.case_id == case.id, EvidenceFile.sha256 == sha,
                                                        EvidenceFile.id != ev.id))
    process_evidence(db, ev, data)
    audit(db, "evidence.uploaded", user, entity_type="evidence", entity_id=ev.id, case_id=case.id, request=request,
          details={"role": ev.evidence_role, "file_type": ev.file_type, "size": ev.size_bytes,
                   "sha256": sha, "status": ev.processing_status})
    db.commit()
    out = evidence_out(db.get(EvidenceFile, ev.id))
    if duplicate:
        out["warning"] = "An identical file has already been uploaded to this case."
    return out


@router.get("/cases/{case_id}/evidence")
def list_case_evidence(case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = get_case_for_user(case_id, user, db)
    return [evidence_out(e) for e in case.evidence]


@router.get("/evidence")
def list_all_evidence(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100),
    role: EvidenceRole | None = None,
    processing_status: ProcessingStatus | None = None,
):
    stmt = select(EvidenceFile).join(Case)
    if user.role_name == RoleName.EDUCATOR:
        stmt = stmt.where(Case.created_by_id == user.id)
    elif user.role_name == RoleName.OFFICER:
        stmt = stmt.where(Case.status != CaseStatus.DRAFT.value)
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrators do not have access to case evidence.")
    if q:
        stmt = stmt.where(EvidenceFile.original_filename.ilike(f"%{q}%") | Case.reference.ilike(f"%{q}%"))
    if role:
        stmt = stmt.where(EvidenceFile.evidence_role == role.value)
    if processing_status:
        stmt = stmt.where(EvidenceFile.processing_status == processing_status.value)
    rows = db.scalars(stmt.order_by(EvidenceFile.created_at.desc()).limit(500)).all()
    return [{**evidence_out(e), "case_reference": e.case.reference, "case_status": e.case.status} for e in rows]


def _get_evidence(evidence_id: int, user: User, db: Session) -> EvidenceFile:
    ev = db.get(EvidenceFile, evidence_id)
    if not ev or not can_view_case(user, ev.case):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence not found.")
    return ev


@router.get("/evidence/{evidence_id}")
def get_evidence(evidence_id: int, request: Request, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    ev = _get_evidence(evidence_id, user, db)
    audit(db, "evidence.viewed", user, entity_type="evidence", entity_id=ev.id, case_id=ev.case_id, request=request)
    db.commit()
    return {**evidence_out(ev, include_text=True), "case_reference": ev.case.reference}


@router.get("/evidence/{evidence_id}/download")
def download_evidence(evidence_id: int, request: Request, inline: bool = False,
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = _get_evidence(evidence_id, user, db)
    try:
        data = get_storage().read("evidence", ev.stored_filename)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_410_GONE, "The file is no longer available (it may have been purged under "
                                                  "the retention policy).") from exc
    audit(db, "evidence.downloaded", user, entity_type="evidence", entity_id=ev.id, case_id=ev.case_id,
          request=request)
    db.commit()
    disposition = "inline" if inline and ev.file_type in ("pdf", "image", "txt") else "attachment"
    return Response(data, media_type=ev.mime_type, headers={
        "Content-Disposition": f'{disposition}; filename="{ev.original_filename}"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"})


@router.patch("/evidence/{evidence_id}")
def update_evidence(evidence_id: int, body: EvidenceUpdate, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    ev = _get_evidence(evidence_id, user, db)
    if not _can_modify(user, ev.case):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This evidence can no longer be modified.")
    if body.evidence_role:
        ev.evidence_role = body.evidence_role.value
    if body.description is not None:
        ev.description = body.description.strip() or None
    audit(db, "evidence.updated", user, entity_type="evidence", entity_id=ev.id, case_id=ev.case_id, request=request)
    db.commit()
    return evidence_out(ev)


@router.delete("/evidence/{evidence_id}", status_code=204)
def delete_evidence(evidence_id: int, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    ev = _get_evidence(evidence_id, user, db)
    if not _can_modify(user, ev.case) or (user.role_name == RoleName.OFFICER and ev.uploaded_by_id != user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This evidence can no longer be removed.")
    get_storage().delete("evidence", ev.stored_filename)
    audit(db, "evidence.deleted", user, entity_type="evidence", entity_id=ev.id, case_id=ev.case_id, request=request,
          details={"filename": ev.original_filename, "sha256": ev.sha256})
    db.delete(ev)
    db.commit()
