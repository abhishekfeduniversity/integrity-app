"""Test fixtures. Tests run against a dedicated PostgreSQL database (TEST_DATABASE_URL) that is rebuilt with
the Alembic migrations, so the migrations themselves are exercised."""

import os
import tempfile

from app.config import Settings, get_settings

_test_url = os.environ.get("TEST_DATABASE_URL") or Settings().test_database_url
if not _test_url:
    raise RuntimeError("Set TEST_DATABASE_URL (see .env.example) to run the tests.")
os.environ.update({
    "DATABASE_URL": _test_url,
    "ENVIRONMENT": "test",
    "STORAGE_DIR": tempfile.mkdtemp(prefix="feduni-test-storage-"),
    "BCRYPT_ROUNDS": "4",
    "REFERENCE_VERIFICATION": "false",
    "SEED_FETCH_OFFICIAL_POLICIES": "false",
    "LLM_PROVIDER": "demo",
})
get_settings.cache_clear()

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import PolicyDocument  # noqa: E402
from app.seed import seed_roles_and_users  # noqa: E402
from app.services.app_settings import ensure_defaults  # noqa: E402
from app.services.policies import ingest_policy  # noqa: E402

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

POLICY_TEXT = """# Definitions
Plagiarism: The presentation of work by another person as one's own work by failing to properly acknowledge \
those persons. Proper acknowledgement means to clearly identify which parts of a work originate from which source.
Collusion: The unauthorised act of a student presenting work, which is the outcome of directly working with \
others, as their own.
Contract cheating: Contracting another person or unauthorised use of artificial intelligence to create part or \
all of assessable content.

# Reporting misconduct
Where a staff member suspects that a student may have engaged in academic misconduct, they should gather \
sufficient supporting information and documentation to enable a report to be submitted where there are \
reasonable grounds for concern.

# Natural justice
Natural justice refers to the requirement to provide an avenue of response and fair procedural process for the \
student where they may be subject to an adverse consequence.
"""

PASSWORDS = {"educator": "Educator#2026", "officer": "Officer#2026", "admin": "Admin#2026!"}
EMAILS = {"educator": "educator@demo.federation.edu.au", "officer": "officer@demo.federation.edu.au",
          "admin": "admin@demo.federation.edu.au", "educator2": "educator2@demo.federation.edu.au"}


@pytest.fixture(scope="session", autouse=True)
def database():
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "alembic"))
    cfg.set_main_option("sqlalchemy.url", _test_url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean(database):
    with engine.begin() as conn:
        tables = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' "
                                   "AND tablename <> 'alembic_version'")).scalars().all()
        conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    db = SessionLocal()
    seed_roles_and_users(db)
    ensure_defaults(db)
    doc = PolicyDocument(title="Test Academic Integrity Procedure", policy_code="TEST1", version_label="1",
                         verification_status="official_source", source_url="https://policy.example/test")
    db.add(doc)
    db.flush()
    ingest_policy(db, doc, "txt", POLICY_TEXT.encode())
    db.close()
    from app.api import auth

    auth._ip_attempts.clear()
    yield


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


class ApiClient(TestClient):
    def login(self, who: str):
        password = PASSWORDS.get(who, PASSWORDS.get(who.rstrip("2"), ""))
        r = self.post("/api/auth/login", json={"email": EMAILS[who], "password": password})
        assert r.status_code == 200, r.text
        self.headers["X-CSRF-Token"] = self.cookies.get("fu_csrf")
        return self


@pytest.fixture
def client():
    return ApiClient(app)


@pytest.fixture
def make_client():
    return lambda: ApiClient(app)


CASE_BODY = {
    "student_number": "30990001", "student_name": "Test Student", "student_email": "test.student@example.edu.au",
    "program": "Bachelor of Testing", "unit_code": "test1001", "unit_title": "Testing Unit",
    "assessment_name": "Essay 1", "assessment_type": "Essay", "submission_date": "2026-03-01",
    "ai_use_condition": "not_permitted", "categories": ["plagiarism"],
    "educator_observations": "Paragraphs appear to match an online article.",
}
