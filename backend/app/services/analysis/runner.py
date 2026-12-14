import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.audit import audit
from app.db import SessionLocal
from app.domain import AnalysisStatus
from app.models import AIAnalysis, AnalysisFinding, Case, PolicyCitation
from app.services.analysis.citations import CrossrefVerifier
from app.services.analysis.engine import run_engine
from app.services.analysis.synthesis import demo_report, llm_report, validate_report
from app.services.llm import AnthropicClient, LLMError, Pseudonymiser, active_provider

logger = logging.getLogger("feduni.integrity.analysis")


def execute_analysis(db: Session, analysis: AIAnalysis, verifier: CrossrefVerifier | None = None) -> AIAnalysis:
    case = db.get(Case, analysis.case_id)
    analysis.status = AnalysisStatus.RUNNING.value
    analysis.started_at = datetime.now(timezone.utc)
    db.commit()
    try:
        result = run_engine(db, case, verifier)
        provider = active_provider()
        report = None
        if provider.name == "anthropic":
            try:
                pseudo = Pseudonymiser(case.student.full_name, case.student.student_number, case.student.email)
                report = validate_report(llm_report(result, AnthropicClient(), pseudo), result)
            except LLMError as exc:
                report = validate_report(demo_report(result), result)
                report.validation_notes.append(f"Claude output was not used: {exc} The deterministic synthesiser "
                                               "was used instead.")
                analysis.llm_provider, analysis.llm_model = "demo", None
        if report is None:
            report = validate_report(demo_report(result), result)

        for f in result.findings:
            analysis.findings.append(AnalysisFinding(
                finding_key=f.key, category=f.category, analyser=f.analyser, evidence_basis=f.evidence_basis,
                title=f.title[:300], detail=f.detail, severity=f.severity, evidence_refs=f.evidence_refs,
                metrics=f.metrics))
        for c in result.citations:
            db.add(PolicyCitation(chunk_id=c["chunk_id"], analysis_id=analysis.id, citation_key=c["key"],
                                  relevance=c["relevance"], context=",".join(c.get("contexts", []))[:120]))
        engine_json = result.to_json()
        engine_json["case_context"].pop("student_name", None)
        engine_json["case_context"].pop("student_number", None)
        analysis.engine_results = engine_json
        analysis.report = report.model_dump()
        analysis.policy_versions = sorted({f"{c['policy_title']} (v{c['version_label']})" for c in result.citations})
        analysis.status = AnalysisStatus.COMPLETED.value
        analysis.completed_at = datetime.now(timezone.utc)
        audit(db, "analysis.completed", None, entity_type="analysis", entity_id=analysis.id, case_id=case.id,
              details={"findings": len(result.findings), "provider": analysis.llm_provider})
        db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Analysis %s failed", analysis.id)
        db.rollback()
        analysis = db.get(AIAnalysis, analysis.id)
        analysis.status = AnalysisStatus.FAILED.value
        analysis.error = f"Analysis failed: {type(exc).__name__}"[:500]
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
    return analysis


def run_analysis_job(analysis_id: int) -> None:
    db = SessionLocal()
    try:
        analysis = db.get(AIAnalysis, analysis_id)
        if analysis:
            execute_analysis(db, analysis)
    finally:
        db.close()
