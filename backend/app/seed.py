"""Seed roles, demo accounts, official policy documents and clearly-labelled synthetic sample cases.

    python -m app.seed                # idempotent
    python -m app.seed --reset-cases  # remove sample cases and recreate them
    python -m app.seed --no-samples   # accounts + policies only
"""

import io
import random
import re
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone

import docx
import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import seed_data as sd
from app.api.auth import DEMO_ACCOUNTS
from app.api.evidence import process_evidence
from app.config import get_settings
from app.db import SessionLocal
from app.domain import AIUseCondition, CaseStatus, Category, EvidenceRole, Outcome, RoleName
from app.models import (
    AIAnalysis,
    Assessment,
    Case,
    CaseCategory,
    CaseComment,
    CaseStatusHistory,
    Course,
    EvidenceFile,
    PolicyDocument,
    Role,
    Student,
    User,
)
from app.security import hash_password
from app.services.analysis.runner import execute_analysis
from app.services.app_settings import ensure_defaults
from app.services.extraction import validate_upload
from app.services.policies import ingest_policy
from app.services.storage import get_storage

OFFICIAL_POLICIES = [
    {
        "title": "Academic Integrity Procedure", "policy_code": "AG1944", "document_type": "procedure",
        "pdf": "https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch1.pdf",
        "source_url": "https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch01.php",
    },
    {
        "title": "Student Misconduct Procedure", "policy_code": "AG2062", "document_type": "procedure",
        "pdf": "https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch2.pdf",
        "source_url": "https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch02.php",
    },
]

EXTRA_USERS = [
    ("educator2@demo.federation.edu.au", "Dr Michael Okafor (Educator)", RoleName.EDUCATOR, "Educator#2026",
     "Institute of Innovation, Science and Sustainability"),
    ("officer2@demo.federation.edu.au", "Emma Walsh (Academic Integrity Officer)", RoleName.OFFICER, "Officer#2026",
     "Student Integrity Team"),
]
DEPARTMENTS = {"educator": "Federation Business School", "integrity_officer": "Student Integrity Team",
               "admin": "Information Technology Services"}


def seed_roles_and_users(db: Session) -> dict[str, User]:
    descriptions = {
        RoleName.EDUCATOR: "Creates and submits potential academic integrity concerns.",
        RoleName.OFFICER: "Reviews submitted concerns and records authorised decisions.",
        RoleName.ADMIN: "Manages users, settings and policy documents. No access to identifiable case records.",
    }
    for name, desc in descriptions.items():
        if not db.scalar(select(Role).where(Role.name == name.value)):
            db.add(Role(name=name.value, description=desc))
    db.flush()
    roles = {r.name: r for r in db.scalars(select(Role)).all()}
    accounts = [(a["email"], a["name"], RoleName(a["role"]), a["password"], DEPARTMENTS[a["role"]])
                for a in DEMO_ACCOUNTS] + EXTRA_USERS
    users = {}
    for email, name, role, password, dept in accounts:
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            user = User(email=email, full_name=name, password_hash=hash_password(password), role_id=roles[role.value].id,
                        department=dept)
            db.add(user)
        users[email] = user
    db.commit()
    return users


def _approval_date(text: str) -> date | None:
    m = re.search(r"Approval date:\s*(\d{1,2} \w+ \d{4})", text)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d %B %Y").date()
    except ValueError:
        return None


def seed_policies(db: Session, admin: User) -> None:
    if not get_settings().seed_fetch_official_policies:
        print("  Skipping official policy download (SEED_FETCH_OFFICIAL_POLICIES=false).")
        return
    for spec in OFFICIAL_POLICIES:
        if db.scalar(select(PolicyDocument).where(PolicyDocument.policy_code == spec["policy_code"])):
            print(f"  Policy {spec['policy_code']} already present.")
            continue
        try:
            resp = httpx.get(spec["pdf"], timeout=30, follow_redirects=True)
            resp.raise_for_status()
            data = resp.content
            validate_upload("policy.pdf", data, 50 * 1024 * 1024)
        except Exception as exc:  # noqa: BLE001
            print(f"  WARNING: could not download {spec['title']} ({exc}). Upload it via the Policy Knowledge Base.")
            continue
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            first_page = pdf[0].get_text()
        approved = _approval_date(first_page)
        stored, sha = get_storage().save("policies", data, ".pdf")
        doc = PolicyDocument(
            title=spec["title"], policy_code=spec["policy_code"], document_type=spec["document_type"],
            source_url=spec["source_url"], version_label=f"Approved {approved:%d %b %Y}" if approved else "Current",
            approval_date=approved, verification_status="official_source",
            original_filename=spec["pdf"].rsplit("/", 1)[-1], stored_filename=stored, sha256=sha,
            uploaded_by_id=admin.id)
        db.add(doc)
        db.flush()
        ingest_policy(db, doc, "pdf", data)
        print(f"  Ingested {spec['title']} ({spec['policy_code']}): {doc.chunk_count} chunks, status {doc.status}.")


def make_docx(text: str, author: str, last_modified_by: str | None = None, editing_minutes: int | None = None) -> bytes:
    d = docx.Document()
    for block in text.split("\n"):
        line = block.strip()
        if not line:
            continue
        if len(line) < 60 and not line.endswith(".") and line[0].isupper() and "(" not in line:
            d.add_heading(line, level=2)
        else:
            d.add_paragraph(line)
    d.core_properties.author = author
    d.core_properties.last_modified_by = last_modified_by or author
    d.core_properties.title = text.split("\n", 1)[0][:80]
    buf = io.BytesIO()
    d.save(buf)
    data = buf.getvalue()
    if editing_minutes is None:
        return data
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            content = src.read(item.filename)
            if item.filename == "docProps/app.xml":
                xml = content.decode()
                if "<TotalTime>" in xml:
                    xml = re.sub(r"<TotalTime>\d*</TotalTime>", f"<TotalTime>{editing_minutes}</TotalTime>", xml)
                else:
                    xml = xml.replace("</Properties>", f"<TotalTime>{editing_minutes}</TotalTime></Properties>")
                content = xml.encode()
            dst.writestr(item, content)
    return out.getvalue()


def _student(db: Session, number: str, name: str, program: str) -> Student:
    s = db.scalar(select(Student).where(Student.student_number == number))
    if not s:
        s = Student(student_number=number, full_name=name, program=program, is_synthetic=True,
                    email=f"{name.split()[0].lower()}.{name.split()[-1].lower()}@students.example.edu.au")
        db.add(s)
        db.flush()
    return s


def _assessment(db: Session, code: str, title: str, name: str, atype: str, condition: AIUseCondition,
                instructions: str, details: str | None = None) -> Assessment:
    course = db.scalar(select(Course).where(Course.code == code))
    if not course:
        course = Course(code=code, title=title, school="Sample school (synthetic)")
        db.add(course)
        db.flush()
    a = db.scalar(select(Assessment).where(Assessment.course_id == course.id, Assessment.name == name))
    if not a:
        a = Assessment(course_id=course.id, name=name, assessment_type=atype, instructions=instructions,
                       ai_use_condition=condition.value, ai_use_details=details)
        db.add(a)
        db.flush()
    return a


def _add_evidence(db: Session, case: Case, user: User, filename: str, data: bytes, role: EvidenceRole,
                  description: str | None = None) -> None:
    v = validate_upload(filename, data, 50 * 1024 * 1024)
    stored, sha = get_storage().save("evidence", data, v.extension)
    ev = EvidenceFile(case_id=case.id, uploaded_by_id=user.id, original_filename=filename, stored_filename=stored,
                      mime_type=v.mime_type, file_type=v.file_type, size_bytes=len(data), sha256=sha,
                      evidence_role=role.value, description=description)
    db.add(ev)
    db.flush()
    process_evidence(db, ev, data)


def _new_case(db: Session, ref_no: int, educator: User, student: Student, assessment: Assessment,
              cats: list[Category], observations: str, submitted: date, **extra) -> Case:
    case = Case(reference=f"AIC-SAMPLE-{ref_no:04d}", student_id=student.id, assessment_id=assessment.id,
                created_by_id=educator.id, status=CaseStatus.DRAFT.value, submission_date=submitted,
                educator_observations=observations, is_sample=True, **extra)
    case.categories = [CaseCategory(category=c.value) for c in cats]
    db.add(case)
    db.flush()
    db.add(CaseStatusHistory(case_id=case.id, from_status=None, to_status=CaseStatus.DRAFT.value,
                             changed_by_id=educator.id, note="Draft created (sample data)"))
    return case


def _move(db: Session, case: Case, to: CaseStatus, by: User, note: str | None = None, when: datetime | None = None):
    db.add(CaseStatusHistory(case_id=case.id, from_status=case.status, to_status=to.value, changed_by_id=by.id,
                             note=note, created_at=when or datetime.now(timezone.utc)))
    case.status = to.value
    if to == CaseStatus.SUBMITTED and not case.submitted_at:
        case.submitted_at = when or datetime.now(timezone.utc)


def seed_cases(db: Session, users: dict[str, User], analyse: bool = True) -> None:
    if db.scalar(select(Case).where(Case.is_sample.is_(True))):
        print("  Sample cases already present (use --reset-cases to recreate).")
        return
    edu = users["educator@demo.federation.edu.au"]
    edu2 = users["educator2@demo.federation.edu.au"]
    off = users["officer@demo.federation.edu.au"]
    today = date.today()

    # 1. Plagiarism – submitted, awaiting review
    a1 = _assessment(db, "ENVSC2001", "Sustainability and Energy Policy (sample)", "Essay 1: Regional energy",
                     "Essay", AIUseCondition.NOT_SPECIFIED,
                     "Write a 1,000 word essay on renewable energy in regional Australia using at least four "
                     "scholarly sources, referenced in APA 7th style.")
    c1 = _new_case(db, 1, edu, _student(db, "30999101", "Liam Hartley", "Bachelor of Environmental Science (sample)"),
                   a1, [Category.PLAGIARISM],
                   "Several paragraphs read very differently to the rest of the essay. A web search located an "
                   "article with what appears to be identical wording. The similarity report shows 41%.",
                   today - timedelta(days=12))
    _add_evidence(db, c1, edu, "Hartley_Essay1.docx", make_docx(sd.PLAGIARISM_SUBMISSION, "Liam Hartley"),
                  EvidenceRole.SUBMISSION, "Student's submitted essay")
    _add_evidence(db, c1, edu, "community_energy_article.txt", sd.SOURCE_ARTICLE.encode(),
                  EvidenceRole.COMPARISON_SOURCE, "Suspected source located online (fictional sample article)")
    _add_evidence(db, c1, edu, "similarity_report.txt", sd.SIMILARITY_REPORT.encode(), EvidenceRole.SIMILARITY_REPORT)
    _move(db, c1, CaseStatus.SUBMITTED, edu, "Submitted for review", datetime.now(timezone.utc) - timedelta(days=3))

    # 2. Unauthorised AI – under investigation
    a2 = _assessment(db, "BUSIN2105", "Business Ethics (sample)", "Assessment 2: Ethics essay", "Essay",
                     AIUseCondition.NOT_PERMITTED,
                     "Individual essay on an ethical issue in the workplace. 1,200 words.",
                     "Generative AI tools must not be used for any part of this assessment (stated in the unit "
                     "description and Moodle assessment page).")
    c2 = _new_case(db, 2, edu, _student(db, "30999102", "Chloe Bennett", "Bachelor of Business (sample)"), a2,
                   [Category.UNAUTHORISED_AI], "The essay contains phrases that appear to be copied from an AI "
                   "chat tool. The student's declaration states ChatGPT was used, although AI was not permitted.",
                   today - timedelta(days=20), student_ai_declaration=sd.AI_DECLARATION)
    _add_evidence(db, c2, edu, "Bennett_EthicsEssay.docx", make_docx(sd.AI_SUBMISSION, "Chloe Bennett"),
                  EvidenceRole.SUBMISSION)
    _add_evidence(db, c2, edu, "Bennett_AI_declaration.txt", sd.AI_DECLARATION.encode(), EvidenceRole.AI_DECLARATION)
    _move(db, c2, CaseStatus.SUBMITTED, edu, "Submitted for review", datetime.now(timezone.utc) - timedelta(days=9))
    _move(db, c2, CaseStatus.UNDER_INVESTIGATION, off, "Reviewed; proceeding to investigation.",
          datetime.now(timezone.utc) - timedelta(days=6))
    c2.assigned_officer_id = off.id
    db.add(CaseComment(case_id=c2.id, author_id=off.id, visibility="officers_only",
                       body="Confirm the AI-use statement shown on the Moodle assessment page at the time of "
                            "submission before contacting the student."))

    # 3. Collusion – additional information required
    a3 = _assessment(db, "ITECH2250", "Agile Project Management (sample)", "Individual reflection", "Reflective journal",
                     AIUseCondition.LIMITED_WITH_ACK, "Write an individual 600 word reflection on your team project.",
                     "AI may be used for grammar checking only, with acknowledgement.")
    c3 = _new_case(db, 3, edu2, _student(db, "30999103", "Noah Fraser", "Bachelor of Information Technology (sample)"),
                   a3, [Category.COLLUSION], "Two individual reflections from members of the same team share long "
                   "identical passages and the same spelling errors.", today - timedelta(days=30),
                   student_ai_declaration="I did not use any AI tools.")
    _add_evidence(db, c3, edu2, "Fraser_reflection.txt", sd.COLLUSION_A.encode(), EvidenceRole.SUBMISSION)
    _add_evidence(db, c3, edu2, "TeamMember_reflection.txt", sd.COLLUSION_B.encode(), EvidenceRole.PEER_SUBMISSION,
                  "Reflection submitted by another member of the same team (sample)")
    _move(db, c3, CaseStatus.SUBMITTED, edu2, "Submitted for review", datetime.now(timezone.utc) - timedelta(days=14))
    _move(db, c3, CaseStatus.INFO_REQUIRED, off, "Please upload the team's shared project documents and confirm "
          "whether collaboration on reflections was permitted.", datetime.now(timezone.utc) - timedelta(days=10))
    c3.assigned_officer_id = off.id
    db.add(CaseComment(case_id=c3.id, author_id=off.id, visibility="shared",
                       body="Additional information requested: Please upload the team's shared project documents "
                            "and confirm whether collaboration on reflections was permitted."))

    # 4. Contract cheating – educator draft
    a4 = _assessment(db, "BUSIN3010", "Strategic Management (sample)", "Major report", "Report",
                     AIUseCondition.PERMITTED_WITH_ACK, "Strategic analysis report of a regional organisation, 2,000 words.",
                     "AI may be used for brainstorming with acknowledgement in an appendix.")
    c4 = _new_case(db, 4, edu, _student(db, "30999104", "Ava Kowalski", "Bachelor of Business (sample)"), a4,
                   [Category.CONTRACT_CHEATING], "The report is written in a style very different from the "
                   "student's weekly reflections. In a follow-up conversation the student was unable to explain "
                   "the resource-based view used in the report.", today - timedelta(days=5),
                   student_discussion_notes="Met with the student on Teams. The student was unable to explain what "
                   "the 'resource-based view' meant and could not describe how the recommendations were developed. "
                   "Student said they 'got some help' but did not elaborate.")
    _add_evidence(db, c4, edu, "Kowalski_MajorReport.docx",
                  make_docx(sd.CONTRACT_SUBMISSION, "EssayPro Writer 07", "EssayPro Writer 07", editing_minutes=3),
                  EvidenceRole.SUBMISSION)
    _add_evidence(db, c4, edu, "Kowalski_weekly_reflections.txt", sd.PRIOR_WORK.encode(), EvidenceRole.PRIOR_WORK,
                  "Weekly reflections submitted earlier in the unit")

    # 5. Fabrication – awaiting review, assigned
    a5 = _assessment(db, "PSYCH2200", "Developmental Psychology (sample)", "Literature review", "Literature review",
                     AIUseCondition.NOT_PERMITTED, "Literature review of at least six peer-reviewed sources.")
    c5 = _new_case(db, 5, edu2, _student(db, "30999105", "Isla Moreau", "Bachelor of Psychological Science (sample)"),
                   a5, [Category.FABRICATION], "Some references could not be found in the library databases and one "
                   "is dated in the future.", today - timedelta(days=25))
    _add_evidence(db, c5, edu2, "Moreau_LitReview.docx", make_docx(sd.FABRICATION_SUBMISSION, "Isla Moreau"),
                  EvidenceRole.SUBMISSION)
    _move(db, c5, CaseStatus.SUBMITTED, edu2, "Submitted for review", datetime.now(timezone.utc) - timedelta(days=8))
    _move(db, c5, CaseStatus.AWAITING_REVIEW, off, "Acknowledged and allocated.",
          datetime.now(timezone.utc) - timedelta(days=7))
    c5.assigned_officer_id = off.id
    db.commit()

    if analyse:
        for case in (c1, c2, c3, c4, c5):
            requester = case.created_by
            analysis = AIAnalysis(case_id=case.id, requested_by_id=requester.id, llm_provider="demo",
                                  embedding_provider=get_settings().embedding_provider)
            db.add(analysis)
            db.commit()
            analysis = execute_analysis(db, analysis)
            print(f"  Analysis for {case.reference}: {analysis.status}, {len(analysis.findings)} findings.")

    _seed_history(db, users)
    print("  Created sample cases.")


def _seed_history(db: Session, users: dict[str, User]) -> None:
    """Older resolved/closed cases (no evidence) so that dashboards and analytics have realistic volumes."""
    rng = random.Random(20260)
    educators = [users["educator@demo.federation.edu.au"], users["educator2@demo.federation.edu.au"]]
    officers = [users["officer@demo.federation.edu.au"], users["officer2@demo.federation.edu.au"]]
    units = [("ENVSC2001", "Sustainability and Energy Policy (sample)"), ("BUSIN2105", "Business Ethics (sample)"),
             ("ITECH2250", "Agile Project Management (sample)"), ("PSYCH2200", "Developmental Psychology (sample)"),
             ("NURBN1012", "Foundations of Nursing (sample)"), ("EDBSC1001", "Education Studies (sample)")]
    weights = [(Category.PLAGIARISM, 6), (Category.UNAUTHORISED_AI, 7), (Category.COLLUSION, 3),
               (Category.CONTRACT_CHEATING, 2), (Category.FABRICATION, 2), (Category.EXAM_CHEATING, 1),
               (Category.DUPLICATE_SUBMISSION, 1)]
    cats = [c for c, w in weights for _ in range(w)]
    outcomes = [Outcome.BREACH_SUBSTANTIATED] * 5 + [Outcome.NO_BREACH] * 3 + [Outcome.INSUFFICIENT_EVIDENCE] * 2 \
        + [Outcome.WITHDRAWN]
    now = datetime.now(timezone.utc)
    for i in range(36):
        code, title = rng.choice(units)
        a = _assessment(db, code, title, f"Assessment {rng.randint(1, 3)} (historical sample)", "Essay",
                        AIUseCondition.NOT_SPECIFIED, "Historical sample assessment.")
        student = _student(db, f"3099{2000 + i}", f"Sample Student {i + 1:02d}", "Sample program")
        submitted = now - timedelta(days=rng.randint(20, 360))
        edu, off = rng.choice(educators), rng.choice(officers)
        category = rng.choice(cats)
        case = _new_case(db, 100 + i, edu, student, a, [category], "Historical synthetic case for analytics.",
                         submitted.date())
        case.created_at = submitted - timedelta(days=2)
        _move(db, case, CaseStatus.SUBMITTED, edu, None, submitted)
        _move(db, case, CaseStatus.AWAITING_REVIEW, off, None, submitted + timedelta(days=2))
        case.assigned_officer_id = off.id
        case.updated_at = submitted + timedelta(days=2)
        stage = rng.random()
        if stage < 0.15:
            continue
        _move(db, case, CaseStatus.UNDER_INVESTIGATION, off, None, submitted + timedelta(days=5))
        case.updated_at = submitted + timedelta(days=5)
        if stage < 0.3:
            continue
        decided = submitted + timedelta(days=rng.randint(10, 45))
        if decided > now:
            continue
        case.outcome = rng.choice(outcomes).value
        case.outcome_rationale = "Synthetic sample outcome."
        case.decided_by_id = off.id
        case.decided_at = decided
        _move(db, case, CaseStatus.RESOLVED, off, None, decided)
        if stage > 0.5:
            case.closed_at = decided + timedelta(days=3)
            _move(db, case, CaseStatus.CLOSED, off, None, case.closed_at)
        case.updated_at = case.closed_at or decided
    db.commit()


def reset_sample_cases(db: Session) -> None:
    storage = get_storage()
    for e in db.scalars(select(EvidenceFile).join(Case).where(Case.is_sample.is_(True))).all():
        storage.delete("evidence", e.stored_filename)
    db.execute(delete(Case).where(Case.is_sample.is_(True)))
    db.commit()


def main(argv: list[str]) -> None:
    db = SessionLocal()
    try:
        print("Seeding roles and demo accounts…")
        users = seed_roles_and_users(db)
        ensure_defaults(db)
        print("Seeding official policy documents…")
        seed_policies(db, users["admin@demo.federation.edu.au"])
        if "--no-samples" in argv:
            return
        if "--reset-cases" in argv:
            reset_sample_cases(db)
        print("Seeding synthetic sample cases…")
        seed_cases(db, users, analyse="--no-analysis" not in argv)
    finally:
        db.close()
    print("Done.")


if __name__ == "__main__":
    main(sys.argv[1:])
