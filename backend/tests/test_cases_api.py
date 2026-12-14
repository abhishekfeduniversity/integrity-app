import io

import docx

from tests.conftest import CASE_BODY

SOURCE = ("Community-owned renewable energy projects have become an important feature of the Australian energy "
          "transition. These projects allow local residents to invest in solar farms, wind turbines and battery "
          "storage that directly benefit their region. One of the main barriers to community energy is access to "
          "the electricity network and the connection costs involved for small projects.")
SUBMISSION = ("Introduction to my essay about regional energy. " + SOURCE +
              " In my own view the barriers can be overcome with better policy.\n\nReferences\n"
              "Smith, J. (2020). Energy for regions. Example Press.")


def _docx(text: str, author: str) -> bytes:
    d = docx.Document()
    for para in text.split("\n"):
        d.add_paragraph(para)
    d.core_properties.author = author
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _create_case_with_evidence(c) -> int:
    case = c.post("/api/cases", json=CASE_BODY).json()
    cid = case["id"]
    r = c.post(f"/api/cases/{cid}/evidence", data={"evidence_role": "student_submission"},
               files={"file": ("essay.docx", _docx(SUBMISSION, "Someone Else"), "application/octet-stream")})
    assert r.status_code == 201, r.text
    assert r.json()["processing_status"] == "extracted"
    r = c.post(f"/api/cases/{cid}/evidence", data={"evidence_role": "comparison_source"},
               files={"file": ("source.txt", SOURCE.encode(), "text/plain")})
    assert r.status_code == 201
    return cid


def test_full_case_lifecycle(make_client):
    edu = make_client().login("educator")
    cid = _create_case_with_evidence(edu)
    detail = edu.get(f"/api/cases/{cid}").json()
    assert detail["reference"].startswith("AIC-") and detail["stage"] == "potential_concern"
    assert detail["assessment"]["unit_code"] == "TEST1001"

    # AI analysis runs as a background task (executed synchronously by the test client).
    r = edu.post(f"/api/cases/{cid}/analyses")
    assert r.status_code == 202
    analysis = edu.get(f"/api/analyses/{r.json()['id']}").json()
    assert analysis["status"] == "completed", analysis
    overlap = [f for f in analysis["findings"] if f["analyser"] == "text_overlap"
               and f["evidence_basis"] == "verified_observation"]
    assert overlap and overlap[0]["evidence_refs"][0]["comparison_excerpt"]
    assert any(f["analyser"] == "document_metadata" for f in analysis["findings"])
    report = analysis["report"]
    finding_keys = {f["key"] for f in analysis["findings"]}
    policy_keys = {c["key"] for c in analysis["citations"]}
    assert analysis["citations"], "policy sections should be retrieved"
    for ca in report["category_assessments"]:
        assert set(ca["supporting_finding_keys"]) <= finding_keys
        assert set(ca["policy_keys"]) <= policy_keys
    assert report["confidence"]["level"] in ("low", "moderate")

    assert edu.post(f"/api/cases/{cid}/submit").status_code == 200
    # Once submitted the educator can no longer edit.
    assert edu.patch(f"/api/cases/{cid}", json=CASE_BODY).status_code == 403

    off = make_client().login("officer")
    assert off.post(f"/api/cases/{cid}/status", json={"status": "closed"}).status_code == 409
    assert off.post(f"/api/cases/{cid}/status", json={"status": "resolved"}).status_code == 409  # no outcome yet
    assert off.post(f"/api/cases/{cid}/status", json={"status": "additional_information_required"}).status_code == 422
    r = off.post(f"/api/cases/{cid}/status", json={"status": "additional_information_required",
                                                   "note": "Please upload the student's draft."})
    assert r.status_code == 200
    assert edu.get(f"/api/cases/{cid}").json()["permissions"]["edit"] is True
    assert edu.post(f"/api/cases/{cid}/submit").status_code == 200

    assert off.post(f"/api/cases/{cid}/status", json={"status": "under_investigation"}).status_code == 200
    r = off.post(f"/api/cases/{cid}/decision", json={"outcome": "no_breach", "rationale": "Source acknowledged "
                                                     "in an appendix.", "confirm_human_review": False})
    assert r.status_code == 422
    r = off.post(f"/api/cases/{cid}/decision", json={"outcome": "no_breach", "rationale": "Source acknowledged "
                                                     "in an appendix.", "confirm_human_review": True})
    assert r.status_code == 200 and r.json()["status"] == "resolved" and r.json()["stage"] == "no_finding"
    assert off.post(f"/api/cases/{cid}/status", json={"status": "closed"}).status_code == 200

    history = off.get(f"/api/cases/{cid}/history").json()
    assert [h["to_status"] for h in history["status_history"]] == [
        "draft", "submitted", "additional_information_required", "submitted", "under_investigation", "resolved",
        "closed"]
    actions = {a["action"] for a in history["activity"]}
    assert {"case.created", "evidence.uploaded", "case.submitted", "case.decision_recorded"} <= actions

    rep = off.post(f"/api/cases/{cid}/reports")
    assert rep.status_code == 201
    pdf = off.get(f"/api/reports/{rep.json()['id']}/download")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_role_based_access(make_client):
    edu = make_client().login("educator")
    cid = _create_case_with_evidence(edu)
    other = make_client().login("educator2")
    off = make_client().login("officer")
    admin = make_client().login("admin")

    assert other.get(f"/api/cases/{cid}").status_code == 404
    assert off.get(f"/api/cases/{cid}").status_code == 404  # drafts are private to their author
    assert admin.get(f"/api/cases/{cid}").status_code == 404
    assert admin.get("/api/evidence").status_code == 403
    assert off.get("/api/cases").json()["total"] == 0

    edu.post(f"/api/cases/{cid}/submit")
    assert off.get(f"/api/cases/{cid}").status_code == 200
    assert other.get("/api/cases").json()["total"] == 0
    assert edu.post(f"/api/cases/{cid}/status", json={"status": "under_investigation"}).status_code == 403
    assert off.post("/api/cases", json=CASE_BODY).status_code == 403
    assert edu.get("/api/users").status_code == 403
    assert edu.get("/api/analytics").status_code == 403
    assert admin.get("/api/analytics").status_code == 200

    # Officer-only comments are hidden from educators.
    off.post(f"/api/cases/{cid}/comments", json={"body": "internal note", "visibility": "officers_only"})
    off.post(f"/api/cases/{cid}/comments", json={"body": "shared note", "visibility": "shared"})
    bodies = [c["body"] for c in edu.get(f"/api/cases/{cid}/comments").json()]
    assert bodies == ["shared note"]


def test_upload_validation(make_client):
    edu = make_client().login("educator")
    cid = edu.post("/api/cases", json=CASE_BODY).json()["id"]
    r = edu.post(f"/api/cases/{cid}/evidence", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 422
    r = edu.post(f"/api/cases/{cid}/evidence", files={"file": ("run.exe", b"MZ....", "application/octet-stream")})
    assert r.status_code == 422
    r = edu.post(f"/api/cases/{cid}/evidence", files={"file": ("../../etc/notes.txt", b"hello world", "text/plain")})
    assert r.status_code == 201 and r.json()["original_filename"] == "notes.txt"


def test_submit_requires_evidence_and_observations(make_client):
    edu = make_client().login("educator")
    cid = edu.post("/api/cases", json={**CASE_BODY, "educator_observations": None}).json()["id"]
    r = edu.post(f"/api/cases/{cid}/submit")
    assert r.status_code == 422 and "evidence" in r.json()["detail"]


def test_dashboard_and_assistant(make_client):
    edu = make_client().login("educator")
    _create_case_with_evidence(edu)
    dash = edu.get("/api/dashboard").json()
    assert dash["cards"]["drafts"] == 1

    conv = edu.post("/api/assistant/conversations", json={}).json()
    r = edu.post(f"/api/assistant/conversations/{conv['id']}/messages",
                 json={"content": "What is the definition of plagiarism and proper acknowledgement?"})
    msg = r.json()["message"]
    assert msg["citations"] and "[P1]" in msg["content"]
    r = edu.post(f"/api/assistant/conversations/{conv['id']}/messages",
                 json={"content": "Is the student guilty and what penalty should apply?"})
    assert "can't determine" in r.json()["message"]["content"]
    assert make_client().login("educator2").get(f"/api/assistant/conversations/{conv['id']}").status_code == 404
