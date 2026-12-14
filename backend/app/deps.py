from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.domain import CaseStatus, RoleName
from app.models import Case, User
from app.security import csrf_matches, resolve_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    sess = resolve_session(db, token) if token else None
    if not sess:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required.")
    if request.method not in SAFE_METHODS and not csrf_matches(
        request.cookies.get(settings.csrf_cookie_name), request.headers.get("X-CSRF-Token")
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token.")
    request.state.user = sess.user
    return sess.user


def require_roles(*roles: RoleName) -> Callable[..., User]:
    allowed = {r.value for r in roles}

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role_name not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to perform this action.")
        return user

    return dependency


def can_view_case(user: User, case: Case) -> bool:
    """Educators see their own cases; officers see every case that has been submitted (drafts stay
    private to their author); administrators do not access identifiable case records."""
    if user.role_name == RoleName.EDUCATOR:
        return case.created_by_id == user.id
    if user.role_name == RoleName.OFFICER:
        return case.status != CaseStatus.DRAFT
    return False


def get_case_for_user(case_id: int, user: User, db: Session) -> Case:
    case = db.scalar(select(Case).where(Case.id == case_id))
    # Respond 404 rather than 403 so that case existence is not disclosed.
    if not case or not can_view_case(user, case):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found.")
    return case
