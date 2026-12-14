from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import policy_out
from app.audit import audit
from app.db import get_db
from app.deps import get_current_user, require_roles
from app.domain import RoleName
from app.models import PolicyDocument, User
from app.schemas import PolicySearch
from app.services.app_settings import get_value
from app.services.extraction import FileValidationError, validate_upload
from app.services.policies import ingest_policy, reembed_all, supersede
from app.services.retrieval import retrieve
from app.services.storage import get_storage

router = APIRouter(prefix="/api/policies", tags=["policies"])


@router.get("")
def list_policies(include_superseded: bool = True, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    stmt = select(PolicyDocument).order_by(PolicyDocument.is_current.desc(), PolicyDocument.title,
                                           PolicyDocument.created_at.desc())
    if not include_superseded:
        stmt = stmt.where(PolicyDocument.is_current.is_(True))
    return [policy_out(p) for p in db.scalars(stmt).all()]


@router.post("", status_code=201)
async def upload_policy(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(..., min_length=3, max_length=255),
    policy_code: str | None = Form(default=None, max_length=40),
    document_type: str = Form(default="procedure", max_length=60),
    version_label: str = Form(default="1", max_length=60),
    source_url: str | None = Form(default=None, max_length=500),
    approval_date: date | None = Form(default=None),
    verification_status: str = Form(default="requires_verification", pattern="^(official_source|requires_verification)$"),
    supersedes_id: int | None = Form(default=None),
    user: User = Depends(require_roles(RoleName.ADMIN)),
    db: Session = Depends(get_db),
):
    if source_url and not source_url.startswith("https://"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Source URL must use https://")
    max_mb = int(get_value(db, "max_upload_mb") or 20)
    data = await file.read(max_mb * 1024 * 1024 + 1)
    try:
        validated = validate_upload(file.filename or "policy", data, max_mb * 1024 * 1024)
    except FileValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    if validated.file_type not in ("pdf", "docx", "txt"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Policy documents must be PDF, DOCX or TXT.")
    stored, sha = get_storage().save("policies", data, validated.extension)
    doc = PolicyDocument(title=title.strip(), policy_code=(policy_code or "").strip() or None,
                         document_type=document_type, version_label=version_label.strip(), source_url=source_url,
                         approval_date=approval_date, verification_status=verification_status,
                         original_filename=(file.filename or "policy")[:255], stored_filename=stored, sha256=sha,
                         uploaded_by_id=user.id)
    db.add(doc)
    db.flush()
    if supersedes_id:
        old = db.get(PolicyDocument, supersedes_id)
        if not old:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The document to supersede was not found.")
        supersede(db, doc, old)
    ingest_policy(db, doc, validated.file_type, data)
    audit(db, "policy.uploaded", user, entity_type="policy", entity_id=doc.id, request=request,
          details={"title": doc.title, "version": doc.version_label, "supersedes": supersedes_id,
                   "status": doc.status})
    db.commit()
    return policy_out(doc)


@router.get("/{policy_id}")
def get_policy(policy_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(PolicyDocument, policy_id)
    if not doc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found.")
    versions = db.scalars(select(PolicyDocument).where(
        (PolicyDocument.policy_code == doc.policy_code) if doc.policy_code else (PolicyDocument.id == doc.id))
        .order_by(PolicyDocument.created_at.desc())).all()
    return {**policy_out(doc), "versions": [policy_out(v) for v in versions],
            "chunks": [{"id": c.id, "index": c.chunk_index, "section": c.section_title, "clause": c.clause_ref,
                        "page": c.page_number, "text": c.text} for c in doc.chunks]}


@router.get("/{policy_id}/download")
def download_policy(policy_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(PolicyDocument, policy_id)
    if not doc or not doc.stored_filename:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy file not found.")
    data = get_storage().read("policies", doc.stored_filename)
    ext = doc.stored_filename.rsplit(".", 1)[-1]
    media = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8"}.get(
        ext, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{doc.original_filename or "policy." + ext}"'})


@router.post("/{policy_id}/retire")
def retire_policy(policy_id: int, request: Request, user: User = Depends(require_roles(RoleName.ADMIN)),
                  db: Session = Depends(get_db)):
    doc = db.get(PolicyDocument, policy_id)
    if not doc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found.")
    doc.is_current = not doc.is_current
    audit(db, "policy.retired" if not doc.is_current else "policy.reinstated", user, entity_type="policy",
          entity_id=doc.id, request=request)
    db.commit()
    return policy_out(doc)


@router.post("/search")
def search_policies(body: PolicySearch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    results = retrieve(db, body.query, k=body.k, include_superseded=body.include_superseded)
    return [r.citation(f"P{i + 1}") | {"vector_similarity": r.vector_similarity, "text_rank": r.text_rank}
            for i, r in enumerate(results)]


@router.post("/reindex")
def reindex(request: Request, user: User = Depends(require_roles(RoleName.ADMIN)), db: Session = Depends(get_db)):
    count = reembed_all(db)
    audit(db, "policy.reindexed", user, request=request, details={"chunks": count})
    db.commit()
    return {"chunks": count}
