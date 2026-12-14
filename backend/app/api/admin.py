from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import audit_out, user_out
from app.audit import audit
from app.db import get_db
from app.deps import require_roles
from app.domain import CaseStatus, RoleName
from app.models import AppSetting, AuditLog, Case, EvidenceFile, Role, User, UserSession
from app.schemas import PasswordReset, SettingUpdate, UserCreate, UserUpdate
from app.security import hash_password, validate_password_strength
from app.services.app_settings import ensure_defaults, get_value
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["admin"])
admin_only = require_roles(RoleName.ADMIN)


def _role(db: Session, name: RoleName) -> Role:
    return db.scalar(select(Role).where(Role.name == name.value))


@router.get("/users")
def list_users(user: User = Depends(admin_only), db: Session = Depends(get_db),
               q: str | None = Query(default=None, max_length=100), role: RoleName | None = None):
    stmt = select(User).join(Role)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%") | User.full_name.ilike(f"%{q}%"))
    if role:
        stmt = stmt.where(Role.name == role.value)
    return [user_out(u) for u in db.scalars(stmt.order_by(User.full_name)).all()]


@router.get("/officers")
def list_officers(user: User = Depends(require_roles(RoleName.OFFICER, RoleName.ADMIN)),
                  db: Session = Depends(get_db)):
    rows = db.scalars(select(User).join(Role).where(Role.name == RoleName.OFFICER.value, User.is_active.is_(True))
                      .order_by(User.full_name)).all()
    return [{"id": u.id, "full_name": u.full_name} for u in rows]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    problem = validate_password_strength(body.password)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, problem)
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists.")
    new = User(email=body.email.lower(), full_name=body.full_name.strip(), password_hash=hash_password(body.password),
               role_id=_role(db, body.role).id, department=body.department)
    db.add(new)
    db.flush()
    audit(db, "user.created", user, entity_type="user", entity_id=new.id, request=request,
          details={"role": body.role.value})
    db.commit()
    return user_out(db.get(User, new.id))


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, request: Request, user: User = Depends(admin_only),
                db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    if target.id == user.id and (body.is_active is False or (body.role and body.role != RoleName.ADMIN)):
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot deactivate or demote your own account.")
    changes = body.model_dump(exclude_unset=True)
    if body.role:
        target.role_id = _role(db, body.role).id
    for field in ("full_name", "department", "is_active"):
        if field in changes:
            setattr(target, field, changes[field])
    if body.is_active is True:
        target.locked_until = None
        target.failed_login_count = 0
    if body.is_active is False or body.role:
        for s in db.scalars(select(UserSession).where(UserSession.user_id == target.id,
                                                      UserSession.revoked_at.is_(None))).all():
            s.revoked_at = datetime.now(timezone.utc)
    audit(db, "user.updated", user, entity_type="user", entity_id=target.id, request=request,
          details={k: (v.value if hasattr(v, "value") else v) for k, v in changes.items()})
    db.commit()
    db.refresh(target)
    return user_out(target)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, body: PasswordReset, request: Request, user: User = Depends(admin_only),
                   db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    problem = validate_password_strength(body.password)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, problem)
    target.password_hash = hash_password(body.password)
    target.locked_until = None
    target.failed_login_count = 0
    for s in db.scalars(select(UserSession).where(UserSession.user_id == target.id,
                                                  UserSession.revoked_at.is_(None))).all():
        s.revoked_at = datetime.now(timezone.utc)
    audit(db, "user.password_reset", user, entity_type="user", entity_id=target.id, request=request)
    db.commit()
    return {"ok": True}


@router.get("/settings")
def list_settings(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    ensure_defaults(db)
    rows = db.scalars(select(AppSetting).order_by(AppSetting.key)).all()
    return [{"key": r.key, "value": (r.value or {}).get("value"), "description": r.description,
             "requires_verification": r.requires_verification, "updated_at": r.updated_at.isoformat()} for r in rows]


@router.patch("/settings/{key}")
def update_setting(key: str, body: SettingUpdate, request: Request, user: User = Depends(admin_only),
                   db: Session = Depends(get_db)):
    row = db.get(AppSetting, key)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown setting.")
    value = body.value
    if key in ("max_upload_mb", "evidence_retention_days") and value not in (None, ""):
        try:
            value = int(value)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A whole number is required.") from exc
        if value < 1 or (key == "max_upload_mb" and value > 100):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Value is out of range.")
    if value == "":
        value = None
    if key == "official_reporting_portal_url" and value and not str(value).startswith("https://"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "URL must start with https://")
    old = (row.value or {}).get("value")
    row.value = {"value": value}
    row.updated_by_id = user.id
    audit(db, "settings.updated", user, entity_type="setting", entity_id=key, request=request,
          details={"old": old, "new": value})
    db.commit()
    return {"key": key, "value": value}


@router.post("/settings/retention/apply")
def apply_retention(request: Request, dry_run: bool = True, user: User = Depends(admin_only),
                    db: Session = Depends(get_db)):
    days = get_value(db, "evidence_retention_days")
    if not days:
        raise HTTPException(status.HTTP_409_CONFLICT, "No evidence retention period is configured.")
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(days))
    files = db.scalars(select(EvidenceFile).join(Case).where(Case.status == CaseStatus.CLOSED.value,
                                                             Case.closed_at.is_not(None),
                                                             Case.closed_at < cutoff)).all()
    if not dry_run:
        storage = get_storage()
        for f in files:
            storage.delete("evidence", f.stored_filename)
            if f.extract:
                db.delete(f.extract)
            f.processing_error = "Purged under retention policy"
        audit(db, "retention.applied", user, request=request, details={"files": len(files), "days": days})
        db.commit()
    return {"dry_run": dry_run, "files": len(files), "retention_days": days}


@router.get("/audit")
def list_audit(user: User = Depends(admin_only), db: Session = Depends(get_db),
               action: str | None = Query(default=None, max_length=80), page: int = Query(default=1, ge=1),
               page_size: int = Query(default=50, ge=1, le=200)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [audit_out(a) for a in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok"}

