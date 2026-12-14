import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User, UserSession

PASSWORD_MIN_LENGTH = 10


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode())
    except ValueError:
        return False


# Used to keep login timing similar whether or not the account exists.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)).decode()


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def validate_password_strength(password: str) -> str | None:
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Password must be at least {PASSWORD_MIN_LENGTH} characters."
    classes = sum(
        [any(c.islower() for c in password), any(c.isupper() for c in password),
         any(c.isdigit() for c in password), any(not c.isalnum() for c in password)]
    )
    if classes < 3:
        return "Password must contain at least three of: lowercase, uppercase, digits, symbols."
    return None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, ip: str | None, user_agent: str | None) -> str:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=_token_hash(token),
            expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
            ip_address=ip,
            user_agent=(user_agent or "")[:255],
        )
    )
    return token


def resolve_session(db: Session, token: str) -> UserSession | None:
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _token_hash(token)))
    now = datetime.now(timezone.utc)
    if not sess or sess.revoked_at or sess.expires_at <= now or not sess.user.is_active:
        return None
    # Sliding expiry, written at most once a minute.
    if (now - sess.last_seen_at).total_seconds() > 60:
        sess.last_seen_at = now
        sess.expires_at = now + timedelta(minutes=get_settings().session_ttl_minutes)
        db.commit()
    return sess


def revoke_session(db: Session, token: str) -> None:
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _token_hash(token)))
    if sess and not sess.revoked_at:
        sess.revoked_at = datetime.now(timezone.utc)
        db.commit()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def csrf_matches(cookie_value: str | None, header_value: str | None) -> bool:
    return bool(cookie_value and header_value and hmac.compare_digest(cookie_value, header_value))
