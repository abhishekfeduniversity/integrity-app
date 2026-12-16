# Federation University – Academic Integrity AI Assistant

A decision-support web application that helps Federation University educators identify, document and manage
**potential** academic integrity concerns, and helps Academic Integrity Officers review them and record authorised
outcomes.

> **Prototype – not an official or endorsed Federation University system.** All demo data is synthetic. The
> assistant supports, and never replaces, professional judgement: it does not decide that misconduct occurred,
> does not suggest penalties, and never treats AI-detection scores as proof.

**Status as of 16 December 2026:** the backend is complete and tested, and the core educator and officer workflow
is working end to end in the UI. Some supporting pages still need to be finished or reviewed. See
[Project status](#project-status) and [What still remains](#what-still-remains).

---

## Contents

- [Key features](#key-features)
- [Architecture](#architecture)
- [Quick start (local)](#quick-start-local)
- [Demo accounts](#demo-accounts)
- [Configuration](#configuration)
- [AI architecture](#ai-architecture)
- [Security and privacy](#security-and-privacy)
- [API overview](#api-overview)
- [Testing](#testing)
- [Project status](#project-status)
- [What still remains](#what-still-remains)
- [Known limitations](#known-limitations)
- [Policy and brand sources](#policy-and-brand-sources)

---

## Key features

- **Role-based access** for Educator, Academic Integrity Officer and Administrator, enforced on every API call.
- **Four-step case wizard:** student and assessment details, concern categories and observations, evidence upload,
  then review and submit. Drafts stay private to their author.
- **Evidence handling:** PDF, DOCX, TXT and image uploads. Files are validated by content (not extension),
  size-limited, stored under random names outside any web root, and hashed (SHA-256). Text and document metadata
  are extracted automatically.
- **AI analysis engine** with traceable findings. Every finding (F1, F2, …) links to exact excerpts in the
  evidence, and every policy statement (P1, P2, …) links to a retrieved policy section.
- **Policy knowledge base (RAG):** the official Academic Integrity Procedure (AG1944) and Student Misconduct
  Procedure (AG2062) are downloaded and indexed during seeding. Policies are versioned; superseded versions are
  kept so earlier analyses keep their citations.
- **Policy-grounded assistant chat** that answers only from retrieved policy text, with citations.
- **Case management:** a searchable, filterable case table; a case page with a procedural-stage tracker; officer
  status workflow, assignment, comments (shared or officer-only), status history, a full audit trail and recording
  of authorised outcomes.
- **Branded PDF reports** that include the mandatory AI decision-support disclaimer, human-review and decision
  sections.
- **De-identified analytics:** counts below 5 are suppressed to reduce the risk of re-identifying students.

The application keeps four procedural stages separate: a **potential concern** (draft), an **allegation
submitted for review**, a **formal investigation**, and a **confirmed finding**. A finding can only be recorded
by an officer, who must confirm that a human review took place.

---

## Architecture

```
┌──────────────────────┐   /api/* (same-origin rewrite)   ┌──────────────────────────┐
│ Next.js 16 frontend  │ ───────────────────────────────▶ │ FastAPI backend           │
│ React 19, TypeScript │  HttpOnly session cookie + CSRF  │ SQLAlchemy 2, Alembic     │
│ Tailwind 4, shadcn/ui│                                  │ Analysis engine, RAG, PDF │
│ (Base UI), Recharts  │                                  └─────────────┬────────────┘
└──────────────────────┘                                                │
                                         ┌──────────────────────────────┴───────────┐
                                         │ PostgreSQL 16 + pgvector (HNSW + GIN FTS) │
                                         └──────────────────────────────────────────┘
                     Optional external services: Claude API, OpenAI embeddings, Crossref
```

| Folder | Contents |
|---|---|
| `backend/app/api/` | REST routers: auth, cases, evidence, analysis/reports, policies, assistant, dashboard/analytics, admin |
| `backend/app/services/` | Text extraction, storage, chunking, embeddings, retrieval, policy ingestion, LLM client, assistant, PDF reports, settings |
| `backend/app/services/analysis/` | Analysers (text overlap, citations/Crossref, AI-use checks, authorship), engine, report schema, synthesis and validation, background runner |
| `backend/app/models.py` | ORM models: users, roles, sessions, students, courses, assessments, cases, case categories, evidence files and extracts, AI analyses and findings, policy documents, chunks and citations, comments, status history, audit logs, reports, chat, settings |
| `backend/alembic/` | Database migrations |
| `backend/app/seed.py` | Demo accounts, official policies and synthetic sample cases |
| `backend/tests/` | Pytest suite (runs against a real PostgreSQL test database) |
| `frontend/src/app/` | App Router pages (`(app)/` holds the pages that require sign-in) |
| `frontend/src/components/` | App shell, case wizard, evidence uploader, analysis view, shared UI |
| `frontend/src/lib/` | API client, types, session context, branding, formatting |

---

## Quick start (local)

No Docker or system PostgreSQL is needed. The `pgserver` Python package bundles PostgreSQL 16 with pgvector.

### Prerequisites

- Python 3.12 and [`uv`](https://docs.astral.sh/uv/) (or `pip`)
- Node.js 20.9 or later (on the development Mac it is installed at `~/.local/node/bin`; add that to `PATH`)
- Internet access the first time you seed, to download the official policy PDFs

### 1. Backend and database

```bash
cd backend
uv venv -p 3.12 && uv pip install -e ".[dev,localdb]"

# Start the local PostgreSQL + pgvector server. This is idempotent and prints the DATABASE_URLs.
.venv/bin/python scripts/dev_db.py

# Create ../.env from the example, then paste in the two URLs printed above
cp ../.env.example ../.env

.venv/bin/alembic upgrade head      # create the schema
.venv/bin/python -m app.seed        # demo accounts, official policies, synthetic cases
.venv/bin/uvicorn app.main:app --port 8010
```

Port **8010** is used because port 8000 is often taken by other tools. Interactive API docs are at
http://localhost:8010/api/docs.

### 2. Frontend

```bash
cd frontend
npm install
echo "API_URL=http://localhost:8010" > .env.local
npx next dev -p 3000
```

Open **http://localhost:3000** and sign in with a demo account.

### Useful commands

| Task | Command (from `backend/`) |
|---|---|
| Stop the local database | `.venv/bin/python scripts/dev_db.py --stop` |
| Recreate the sample cases | `.venv/bin/python -m app.seed --reset-cases` |
| Seed only accounts and policies | `.venv/bin/python -m app.seed --no-samples` |
| Run the backend tests | `.venv/bin/pytest` |

Using a normal PostgreSQL server instead: create the `feduni_integrity` and `feduni_integrity_test` databases,
run `CREATE EXTENSION vector;` in each, and set `DATABASE_URL` and `TEST_DATABASE_URL` accordingly.

---

## Demo accounts

These appear on the sign-in page while `DEMO_MODE=true`.

| Role | Email | Password |
|---|---|---|
| Educator | `educator@demo.federation.edu.au` | `Educator#2026` |
| Educator (second) | `educator2@demo.federation.edu.au` | `Educator#2026` |
| Academic Integrity Officer | `officer@demo.federation.edu.au` | `Officer#2026` |
| Academic Integrity Officer (second) | `officer2@demo.federation.edu.au` | `Officer#2026` |
| Administrator | `admin@demo.federation.edu.au` | `Admin#2026!` |

Seeding creates five detailed sample cases, each with evidence and a completed analysis:

| Case | Concern | Status |
|---|---|---|
| AIC-SAMPLE-0001 | Plagiarism | Submitted |
| AIC-SAMPLE-0002 | Unauthorised AI use | Under Investigation |
| AIC-SAMPLE-0003 | Collusion | Additional Information Required |
| AIC-SAMPLE-0004 | Contract cheating | Draft |
| AIC-SAMPLE-0005 | Fabricated references | Awaiting Review |

It also creates 36 historical cases (no evidence) so the dashboards and analytics have realistic volumes. Every
student, document and outcome is fictional.

---

## Configuration

All settings are environment variables; `.env.example` documents every one. The most important:

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` / `TEST_DATABASE_URL` | – | PostgreSQL connection strings (psycopg 3) |
| `DEMO_MODE` | `true` | Show demo accounts on the sign-in page. Set to `false` in production. |
| `LLM_PROVIDER` | `demo` | `demo` (deterministic, offline) or `anthropic` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | – | Claude credentials and model |
| `ALLOW_EXTERNAL_AI_PROCESSING` | `false` | Must also be `true` before any evidence excerpts are sent to Claude (requires privacy approval) |
| `EMBEDDING_PROVIDER` | `hashing` | `hashing` (local) or `openai` (needs `OPENAI_API_KEY`). Re-index policies after changing it. |
| `REFERENCE_VERIFICATION` | `true` | Check reference lists against the Crossref API |
| `STORAGE_DIR`, `MAX_UPLOAD_MB` | `backend/storage`, `20` | Where evidence, policies and reports are stored; upload size limit |
| `COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `SESSION_TTL_MINUTES`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES` | `480`, `5`, `15` | Session length and account lockout |

Some settings can also be changed at runtime by an administrator (stored in the `app_settings` table): upload
limit, evidence retention period, case reference prefix, reporting-pathway guidance and the official reporting
portal URL. Values the University has not confirmed are flagged **"Requires University verification"**, and
none are invented. For example, the evidence retention period ships empty, so purging is disabled until it is set.

---

## AI architecture

The analysis runs as a pipeline. **Deterministic analysers produce the evidence; a language model only
summarises it.**

1. **Extraction:** PyMuPDF (PDF text and metadata), python-docx (text, tables, author and editing-time metadata),
   UTF-8 text. Images are stored for visual review; OCR is not configured.
2. **Analysers.** Each produces findings with exact excerpts and their character offsets:
   - **Plagiarism and collusion:** word-shingle passage matching against the *documents supplied to the case
     only*, with gap merging, detection of quotation marks and nearby citations, and shared unusual or misspelt
     words between students.
   - **Duplicate submission:** the same matching against the student's own prior work.
   - **Citations:** reference-list parsing, in-text citation matching, future-dated references, and Crossref
     verification with retry. A reference that can't be found is reported as *"could not be verified"*, never
     as fabricated.
   - **AI use:** compares the student's declaration with the assessment's AI-use conditions and finds verbatim
     chat-tool artefacts (for example "As an AI language model" or `utm_source=chatgpt.com`). There is **no
     AI-authorship detection.**
   - **Contract cheating indicators:** document metadata (author mismatch, very little editing time), writing
     differences compared with prior work (always flagged as a "possible interpretation"), and the educator's
     documented discussion with the student.
3. **Policy retrieval (RAG):** structure-aware chunks (section, clause/activity and page), embedded and stored in
   pgvector with an HNSW index. Search fuses vector similarity with PostgreSQL full-text ranking (reciprocal-rank
   fusion). Only current policy versions are searched for new questions.
4. **Synthesis:** builds the 11-section report (case overview, evidence summary, potential categories,
   observations, highlighted evidence, policy references, evidence supporting each concern, alternative
   explanations, missing information, confidence and limitations, next steps).
   - **Demo provider:** a deterministic synthesiser that works only from the findings and retrieved policy text.
   - **Claude provider:** structured JSON output. Student names, IDs and emails are pseudonymised before sending.
5. **Validation:** the report is checked against a Pydantic schema. References to unknown F# or P# keys are
   removed. Confidence is capped at "moderate". Wording that decides guilt or proposes a penalty causes the
   output to be rejected (and the deterministic synthesiser is used instead).

Each observation is labelled as a **verified observation**, a **possible interpretation** or an **unsupported
assumption**.

---

## Security and privacy

- **Sign-in and sessions:** bcrypt password hashes. Server-side sessions with an HttpOnly, SameSite cookie;
  session tokens are stored only as SHA-256 hashes. The session expiry slides with activity and sessions can be
  revoked.
- **Login protection:** account lockout and per-IP rate limiting, generic error messages, and equal response
  timing whether or not the account exists.
- **CSRF:** a double-submit token is required for every state-changing request.
- **Access control (RBAC):**
  - Educators see only their own cases.
  - Officers see submitted cases; drafts stay private to the educator.
  - Administrators cannot access identifiable case records or evidence.
  - Cases a user may not see return 404, so their existence isn't disclosed.
- **Uploads:** checked by content (magic bytes, opened by the parser); macro-enabled DOCX and zip bombs are
  rejected; filenames are sanitised; files are stored with `0600` permissions and served with `nosniff`, a
  restrictive CSP and `no-store`.
- **Audit log:** every view, upload, download, status change, decision, report and admin action is recorded.
  Analytics are aggregate-only, with small counts suppressed.
- **Errors:** unhandled exceptions return a generic message; details are written only to the server log.
- **Secrets:** no secrets are committed; `.env` is git-ignored.
- **Privacy:** external AI processing is off by default and needs explicit opt-in. Designed with the Australian
  Privacy Principles in mind, but **not yet assessed** by the University.

---

## API overview

The full OpenAPI specification is served at `/api/docs` (44 paths). Main groups:

| Group | Endpoints |
|---|---|
| Auth | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/auth/change-password`, `GET /api/auth/demo-accounts` |
| Cases | `GET/POST /api/cases`, `GET/PATCH/DELETE /api/cases/{id}`, `POST …/submit`, `…/status`, `…/assign`, `…/decision`, `GET/POST …/comments`, `GET …/history` |
| Evidence | `POST/GET /api/cases/{id}/evidence`, `GET /api/evidence`, `GET/PATCH/DELETE /api/evidence/{id}`, `GET …/download` |
| Analysis and reports | `POST/GET /api/cases/{id}/analyses`, `GET /api/analyses/{id}`, `POST /api/cases/{id}/reports`, `GET /api/reports`, `GET /api/reports/{id}/download` |
| Policies | `GET/POST /api/policies`, `GET /api/policies/{id}`, `…/download`, `…/retire`, `POST /api/policies/search`, `POST /api/policies/reindex` |
| Assistant | `GET /api/assistant/suggestions`, conversations CRUD, `POST …/conversations/{id}/messages` |
| Dashboard and analytics | `GET /api/meta`, `GET /api/dashboard`, `GET /api/analytics` |
| Admin | `/api/users` CRUD and reset password, `GET /api/officers`, `/api/settings`, `POST /api/settings/retention/apply`, `GET /api/audit`, `GET /api/health` |

**Case status workflow (officer-controlled):**

```
Draft ──submit──▶ Submitted ─▶ Awaiting Review ─▶ Under Investigation ─▶ Resolved ─▶ Closed
                     │               │                  │   ▲                ▲
                     └──▶ Additional Information Required ──┘   └── Referred ──┘
```

An educator can resubmit a case that is in Additional Information Required. A case can only be resolved once an
outcome has been recorded.

---

## Testing

```bash
cd backend && .venv/bin/pytest        # 20 tests, about 10 seconds
```

The tests run against `TEST_DATABASE_URL`, which is rebuilt from the Alembic migrations, so the migrations are
tested too. They cover:

- sign-in, logout, lockout and CSRF
- role-based access, including draft privacy, officer-only comments and administrator isolation
- the full case lifecycle and status rules
- upload validation and path traversal
- PDF and DOCX extraction
- text overlap, citation consistency and Crossref (mocked)
- AI-use checks, report validation (blocking guilt or penalty wording) and pseudonymisation
- policy retrieval and versioning
- the assistant's refusal to make decisions

On the frontend, `npx tsc --noEmit` and `npx eslint` pass for the committed code. There are no automated frontend
tests yet (see below).

---

## Project status

✅ Done and verified  · 🟡 Built but not yet reviewed or committed  · ❌ Not done

### Backend

| Area | Status |
|---|---|
| Database schema and migrations (pgvector, HNSW, full-text search) | ✅ |
| Authentication, sessions, CSRF, lockout, RBAC | ✅ |
| Case CRUD, workflow, assignment, decisions, comments, history, audit | ✅ |
| Evidence upload, validation, extraction, secure download | ✅ |
| Analysis engine, demo synthesiser, Claude provider and validation | ✅ (the Claude path is implemented and unit-validated, but **not yet run against the live API**: no key was available) |
| Policy ingestion, versioning, hybrid retrieval, assistant | ✅ |
| PDF report generation | ✅ |
| Analytics, users, settings, retention, audit APIs | ✅ |
| Seed data (official policies and synthetic cases) | ✅ |
| Automated tests (20) | ✅ |

### Frontend pages

| # | Page | Route | Status |
|---|---|---|---|
| 1 | Login | `/login` | ✅ |
| 2 | Dashboard (educator, officer, admin views) | `/dashboard` | ✅ |
| 3 | New integrity case (4-step wizard) | `/cases/new`, `/cases/{id}/edit` | ✅ |
| 4 | Case submission review | wizard step 4 | ✅ |
| 5 | AI analysis results | `/cases/{id}/analysis` | ✅ |
| 6 | Case management | `/cases` | ✅ |
| 7 | Individual case details | `/cases/{id}` | ✅ |
| 8 | AI assistant chat | `/assistant` | 🟡 |
| 9 | Policy knowledge base (list and detail) | `/policies`, `/policies/{id}` | 🟡 |
| 10 | Evidence management | `/evidence` | 🟡 |
| 11 | Reports | `/reports` | 🟡 |
| 12 | Analytics | `/analytics` | 🟡 |
| 13 | User management | `/admin/users` | 🟡 |
| 14 | Application settings | `/admin/settings` | ❌ returns 404 |
| – | Audit log | `/admin/audit` | ❌ returns 404 |
| – | Account and password | `/account` | ❌ returns 404 |

The 🟡 pages were generated by a background task that was cancelled before it finished. They compile and load,
but nobody has clicked through them yet, and they are **only on the local machine; they have not been committed
or pushed.**

---

## What still remains

In priority order:

1. **Build the missing pages.** Settings (`/admin/settings`), Audit log (`/admin/audit`) and Account
   (`/account`). The APIs they need already exist; until then, the sidebar and user-menu links to these pages
   are broken.
2. **Review and finish the 🟡 pages.** Check every button and form against the API, the role restrictions and
   the brand styling, then commit and push them.
3. **Run a full browser walkthrough of the user journey.** Educator creates a case → uploads evidence → runs the
   analysis → submits; officer reviews → requests more information → educator resubmits → officer records the
   outcome → closes the case → downloads the PDF. Repeat at tablet and mobile widths.
4. **Add frontend tests.** For example, Playwright end-to-end tests of the journey above and of role restrictions.
5. **Check the production build.** Run `next build` and `next start`. Only the dev server has been used so far.
6. **Run the live AI integrations.** Test Claude with a real key (with `ALLOW_EXTERNAL_AI_PROCESSING=true`, after
   privacy approval) and OpenAI embeddings, then compare the output quality with the demo provider.
7. **Prepare for deployment.**
   - Dockerfiles or compose, and HTTPS (`COOKIE_SECURE=true`).
   - An object-storage implementation behind the `LocalStorage` interface.
   - A proper job queue instead of FastAPI's in-process background tasks.
   - A shared (Redis) store for the login rate limiter.
   - A scheduled job for evidence retention.
8. **University integration and verification.**
   - Single sign-on (Azure AD/Entra) instead of local passwords.
   - Scope officer access by School or Institute.
   - Link to the official reporting portal.
   - Confirm the retention period and reporting-pathway wording.
   - Ingest the "Work instructions for assessing and reporting academic misconduct" (its official link currently
     returns 404).
   - A privacy impact assessment.
   - Brand approval from Marketing.
9. **Housekeeping.** Remove the stray `.agent_scratch/` folder and the empty `docs/` and `scripts/` folders, fix
   15 cosmetic long-line lint warnings, and replace the default `frontend/README.md`.

---

## Known limitations

- **Plagiarism checks are limited to the case:** overlap is measured only against documents uploaded to that case.
  There is no internet-wide or Turnitin-style database comparison, and no similarity percentage is invented.
  Figures from uploaded similarity reports are quoted, not recalculated.
- **No AI-authorship detection,** by design. AI-detector scores in uploaded reports are labelled "unsupported
  assumption".
- **Writing-style measures are weak indicators:** they are unreliable for short texts and are always presented
  as possible interpretations.
- **Crossref coverage:** books, grey literature and web pages are often unindexed, so "could not be verified" is
  common and expected.
- **Demo embeddings:** the default `hashing` embeddings are lexical, not semantic. Hybrid full-text ranking makes
  up much of the difference, but semantic recall improves with `EMBEDDING_PROVIDER=openai`.
- **No OCR:** images and scanned PDFs are stored for visual review only.
- **In-process scaling:** analysis jobs and the login rate limiter run inside the API process, so they are not
  suitable for multiple instances yet.
- **Unverified mapping:** how statuses and stages map to the University's official process (including the
  official reporting portal) still needs University verification.

---

## Policy and brand sources

- [Academic Integrity Procedure (AG1944)](https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch01.php),
  approved 1 April 2026
- [Student Misconduct Procedure (AG2062)](https://policy.federation.edu.au/academic_governance/procedures/academic_integrity/ch02.php),
  approved 18 September 2026
- [Academic integrity information for students](https://www.federation.edu.au/students/study-skills/academic-integrity/)
- **Logo:** the official 2024 logo published on [federation.edu.au](https://www.federation.edu.au), unmodified.
- **Colours:** navy `#041243`, royal blue `#0602ff`, blue `#22397e`, purple `#7d127a`, mint `#69dfa1`.
- **Typefaces:** Sora (headings) and Inter (body), as used on federation.edu.au.

These assets were taken from the public website and need confirmation from the University's Marketing & Brand
team before any production use (see `frontend/src/lib/brand.ts`). Policy documents are indexed as published.
Re-upload them through the knowledge base whenever the University revises them.
