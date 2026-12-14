import io

import docx
import httpx
import pymupdf
import pytest

from app.services.analysis import ai_use, citations, text_match
from app.services.analysis.citations import CrossrefVerifier, Reference
from app.services.analysis.engine import EngineResult, FindingData
from app.services.analysis.synthesis import demo_report, validate_report
from app.services.extraction import FileValidationError, extract_text, validate_upload
from app.services.llm import LLMError, Pseudonymiser
from app.services.retrieval import retrieve

MB = 1024 * 1024


def test_pdf_and_docx_extraction():
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Academic integrity test document.")
    pdf.set_metadata({"author": "Jane Tester"})
    data = pdf.tobytes()
    assert validate_upload("a.pdf", data, MB).file_type == "pdf"
    ex = extract_text("pdf", data)
    assert "Academic integrity test document." in ex.text and ex.metadata["author"] == "Jane Tester"

    d = docx.Document()
    d.add_heading("Heading", level=1)
    d.add_paragraph("Body paragraph.")
    d.core_properties.author = "Ghost Writer"
    buf = io.BytesIO()
    d.save(buf)
    ex = extract_text("docx", buf.getvalue())
    assert "## Heading" in ex.text and "Body paragraph." in ex.text and ex.metadata["author"] == "Ghost Writer"


def test_rejects_spoofed_and_macro_files():
    with pytest.raises(FileValidationError):
        validate_upload("x.docx", b"PK\x03\x04garbage", MB)
    buf = io.BytesIO()
    import zipfile

    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<xml/>")
        z.writestr("word/vbaProject.bin", "macro")
    with pytest.raises(FileValidationError, match="Macro"):
        validate_upload("x.docx", buf.getvalue(), MB)
    with pytest.raises(FileValidationError, match="maximum size"):
        validate_upload("x.txt", b"a" * (MB + 1), MB)


def test_text_overlap_detects_passages_and_quotes():
    source = "the quick brown fox jumps over the lazy dog while the farmer watches from the old wooden gate"
    sub = f'My essay. "{source}" (Smith, 2020). Then my own words follow here at length without copying.'
    result = text_match.compare(sub, source)
    assert len(result.passages) == 1
    p = result.passages[0]
    assert p.quoted and p.citation_nearby and p.token_length >= 10
    assert text_match.compare("completely different words entirely here now", source).passages == []


def test_citation_consistency():
    text = ("Claims are made (Brown, 2019) and (Green, 2031).\n\nReferences\n"
            "Green, A. (2031). Future work. Journal of Tomorrow, 1(1), 1-2.\n"
            "White, B. (2018). Uncited source. Publisher.\n")
    ca = citations.analyse_citations(text, reference_year_limit=2026)
    assert ca.style == "author-date"
    assert [c["text"] for c in ca.unmatched_citations] == ["Brown, 2019"]
    assert ca.future_dated == [1]
    assert ca.uncited_references == [2]


def test_unverifiable_reference_is_not_labelled_fabricated():
    transport = httpx.MockTransport(lambda req: httpx.Response(404, json={}))
    verifier = CrossrefVerifier(client=httpx.Client(transport=transport))
    ref = Reference(1, "X (2020). Title.", "X", "2020", "Title", "10.1234/missing", None)
    result = verifier.verify(ref)
    assert result["status"] == "not_found" and "fabricat" not in result["note"].lower()

    def found(req):
        item = {"title": ["Limitless worker surveillance"], "issued": {"date-parts": [[2017]]}, "DOI": "10.1/x"}
        return httpx.Response(200, json={"message": {"items": [item]}})
    verifier = CrossrefVerifier(client=httpx.Client(transport=httpx.MockTransport(found)))
    ref = Reference(1, "raw", "Ajunwa", "2017", "Limitless worker surveillance", None, None)
    assert verifier.verify(ref)["status"] == "verified"


def test_ai_declaration_and_artefacts():
    assert ai_use.classify_declaration("I did not use any AI tools.")["status"] == "declared_none"
    decl = ai_use.classify_declaration("I used ChatGPT to structure my essay.")
    assert decl["status"] == "declared_use" and "chatgpt" in decl["tools"]
    assert ai_use.condition_conflict("not_permitted", decl)
    assert ai_use.condition_conflict("permitted_with_acknowledgement", decl) is None
    arts = ai_use.find_artefacts("See https://x.org/a?utm_source=chatgpt.com. As an AI language model I agree.")
    assert len(arts) == 1 and "ChatGPT" in arts[0].label and "Self-description" in arts[0].label
    far = ai_use.find_artefacts("As an AI language model, yes." + " filler" * 40 + " utm_source=chatgpt.com")
    assert len(far) == 2


def _result(findings, citations_):
    return EngineResult(findings=findings, citations=citations_, evidence=[
        {"evidence_file_id": 1, "filename": "a.docx", "role": "student_submission", "word_count": 500,
         "file_type": "docx", "processing_status": "extracted", "page_count": None, "description": None}],
        missing_information=[], limitations=[], analysers_run=[], reference_checks=[], overlap_summary=[],
        case_context={"reference": "AIC-1", "assessment_name": "Essay", "assessment_type": "Essay",
                      "unit_code": "T1", "unit_title": None, "categories": ["plagiarism"],
                      "ai_use_condition": "not_specified", "educator_observations": "x"}, generated_at="now")


def test_report_validation_removes_untraceable_references_and_blocks_verdicts():
    f = FindingData("F1", "plagiarism", "text_overlap", "verified_observation", "t", "d", "significant")
    cit = {"key": "P1", "contexts": ["plagiarism"], "policy_title": "P", "section": "S"}
    result = _result([f], [cit])
    report = demo_report(result)
    report.category_assessments[0].supporting_finding_keys.append("F99")
    report.policy_references.append(report.policy_references[0].model_copy(update={"key": "P42"}))
    report.confidence.level = "high"
    validated = validate_report(report, result)
    assert validated.category_assessments[0].supporting_finding_keys == ["F1"]
    assert {p.key for p in validated.policy_references} == {"P1"}
    assert validated.confidence.level == "moderate" and validated.validation_notes

    bad = demo_report(result)
    bad.case_overview = "The student is guilty of plagiarism."
    with pytest.raises(LLMError):
        validate_report(bad, result)


def test_pseudonymiser():
    p = Pseudonymiser("Jane Citizen", "30123456", "jane@x.edu")
    assert p.apply("Jane Citizen (30123456, jane@x.edu) and Citizen") == \
        "[STUDENT] ([STUDENT_ID], [STUDENT_EMAIL]) and [STUDENT]"


def test_policy_retrieval_and_versioning(db):
    from app.models import PolicyDocument
    from app.services.policies import ingest_policy, supersede

    top = retrieve(db, "what is collusion with others", k=3)
    assert top and "ollusion" in top[0].chunk.text

    old = db.query(PolicyDocument).one()
    new = PolicyDocument(title="Test Procedure v2", version_label="2", verification_status="official_source")
    db.add(new)
    db.flush()
    supersede(db, new, old)
    ingest_policy(db, new, "txt", b"# Collusion\nCollusion is now defined in version two of this procedure text.")
    assert all(r.chunk.document_id == new.id for r in retrieve(db, "collusion", k=5))
    assert any(r.chunk.document_id == old.id for r in retrieve(db, "collusion", k=10, include_superseded=True))
    assert old.chunks, "superseded chunks are retained for historical citations"
