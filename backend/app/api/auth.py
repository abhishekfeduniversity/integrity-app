import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import user_out
from app.audit import audit
from app.config import get_settings
from app.db import get_db
from app.deps import client_ip, get_current_user
from app.models import User
from app.schemas import LoginRequest, PasswordChange
from app.security import (
    burn_password_check,
    create_session,
    hash_password,
    new_csrf_token,
    revoke_session,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_ip_attempts: dict[str, deque] = defaultdict(deque)
IP_WINDOW_SECONDS, IP_MAX_ATTEMPTS = 300, 30

DEMO_ACCOUNTS = [
    {"role": "educator", "email": "educator@demo.federation.edu.au", "password": "Educator#2026",
     "name": "Dr Sarah Mitchell (Educator)"},
    {"role": "integrity_officer", "email": "officer@demo.federation.edu.au", "password": "Officer#2026",
     "name": "James Nguyen (Academic Integrity Officer)"},
    {"role": "admin", "email": "admin@demo.federation.edu.au", "password": "Admin#2026!",
     "name": "Priya Raman (Administrator)"},
]


def _ip_limited(ip: str) -> bool:
    now = time.monotonic()
    q = _ip_attempts[ip]
    while q and now - q[0] > IP_WINDOW_SECONDS:
        q.popleft()
    q.append(now)
    return len(q) > IP_MAX_ATTEMPTS


def _set_cookies(response: Response, token: str) -> None:
    s = get_settings()
    max_age = s.session_ttl_minutes * 60
    response.set_cookie(s.session_cookie_name, token, max_age=max_age, httponly=True, secure=s.cookie_secure,
                        samesite="lax", path="/")
    response.set_cookie(s.csrf_cookie_name, new_csrf_token(), max_age=max_age, httponly=False,
                        secure=s.cookie_secure, samesite="strict", path="/")


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request) or "unknown"
    if _ip_limited(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts. Please wait and retry.")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    generic = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    now = datetime.now(timezone.utc)
    if not user:
        burn_password_check(body.password)
        raise generic
    if user.locked_until and user.locked_until > now:
        burn_password_check(body.password)
        raise HTTPException(status.HTTP_423_LOCKED, "This account is temporarily locked after repeated failed "
                                                    "sign-in attempts. Try again later or contact an administrator.")
    if not verify_password(body.password, user.password_hash) or not user.is_active:
        user.failed_login_count += 1
        if user.failed_login_count >= s.login_max_attempts:
            user.locked_until = now + timedelta(minutes=s.login_lockout_minutes)
            user.failed_login_count = 0
            audit(db, "auth.account_locked", user, entity_type="user", entity_id=user.id, request=request)
        audit(db, "auth.login_failed", user, entity_type="user", entity_id=user.id, request=request)
        db.commit()
        raise generic
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    token = create_session(db, user, ip, request.headers.get("user-agent"))
    audit(db, "auth.login", user, entity_type="user", entity_id=user.id, request=request)
    db.commit()
    _set_cookies(response, token)
    return {"user": user_out(user)}


@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    s = get_settings()
    token = request.cookies.get(s.session_cookie_name)
    if token:
        revoke_session(db, token)
    audit(db, "auth.logout", user, entity_type="user", entity_id=user.id, request=request)
    db.commit()
    response.delete_cookie(s.session_cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_out(user)}


@router.post("/change-password")
def change_password(body: PasswordChange, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    problem = validate_password_strength(body.new_password)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, problem)
    db_user = db.get(User, user.id)
    db_user.password_hash = hash_password(body.new_password)
    audit(db, "auth.password_changed", user, entity_type="user", entity_id=user.id, request=request)
    db.commit()
    return {"ok": True}


@router.get("/demo-accounts")
def demo_accounts():
    if not get_settings().demo_mode:
        return {"enabled": False, "accounts": []}
    return {"enabled": True, "accounts": DEMO_ACCOUNTS}
