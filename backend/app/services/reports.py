"""Branded PDF decision-support report."""

import io
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.domain import (
    AI_CONDITION_LABELS,
    CATEGORY_LABELS,
    OUTCOME_LABELS,
    STAGE_LABELS,
    STATUS_LABELS,
)
from app.models import AIAnalysis, Case, CaseComment, CaseStatusHistory

LOGO = Path(__file__).resolve().parent.parent / "assets" / "feduni_logo.png"
NAVY = colors.HexColor("#041243")
BLUE = colors.HexColor("#22397e")
ROYAL = colors.HexColor("#0602ff")
PURPLE = colors.HexColor("#7d127a")
GREY = colors.HexColor("#413e3d")
LIGHT = colors.HexColor("#e0e9f2")
RULE = colors.HexColor("#cdd0d9")

DISCLAIMER = ("This report is an AI-generated decision-support document. It does not establish that academic "
              "misconduct has occurred. All findings require appropriate human review under Federation University's "
              "applicable policies and procedures.")

BASIS_LABELS = {"verified_observation": "Verified observation", "possible_interpretation": "Possible interpretation",
                "unsupported_assumption": "Unsupported assumption"}


def _styles():
    ss = getSampleStyleSheet()
    base = ParagraphStyle("Body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13,
                          textColor=GREY, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("T", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY),
        "subtitle": ParagraphStyle("ST", parent=base, fontSize=10.5, textColor=BLUE),
        "h1": ParagraphStyle("H1", parent=base, fontName="Helvetica-Bold", fontSize=12.5, leading=16, textColor=NAVY,
                             spaceBefore=12, spaceAfter=5),
        "h2": ParagraphStyle("H2", parent=base, fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=BLUE,
                             spaceBefore=6, spaceAfter=3),
        "body": base,
        "small": ParagraphStyle("S", parent=base, fontSize=8, leading=10.5),
        "quote": ParagraphStyle("Q", parent=base, fontName="Helvetica-Oblique", fontSize=8.5, leading=11.5,
                                leftIndent=8, textColor=colors.HexColor("#333333")),
        "disclaimer": ParagraphStyle("D", parent=base, fontName="Helvetica-Bold", fontSize=9, leading=12.5,
                                     textColor=PURPLE),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def _kv_table(rows, st) -> Table:
    data = [[_p(k, st["small"]), _p(v if v not in (None, "") else "—", st["body"])] for k, v in rows]
    t = Table(data, colWidths=[45 * mm, 125 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, -1), LIGHT),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _grid(header, rows, widths, st) -> Table:
    data = [[_p(h, st["small"]) for h in header]] + [[_p(c, st["small"]) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _decorate(case_ref: str):
    def draw(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setFillColor(NAVY)
        canvas.rect(0, h - 6 * mm, w, 6 * mm, stroke=0, fill=1)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GREY)
        canvas.drawString(18 * mm, 10 * mm, f"Case {case_ref}  ·  CONFIDENTIAL – contains personal information. "
                                            "Handle under University privacy requirements.")
        canvas.drawRightString(w - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def build_case_report(case: Case, analysis: AIAnalysis | None, comments: list[CaseComment],
                      history: list[CaseStatusHistory], generated_by: str) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=f"Academic Integrity Case Report {case.reference}",
                            author="Federation University – Academic Integrity AI Assistant")
    story = []
    if LOGO.exists():
        story.append(Image(str(LOGO), width=60 * mm, height=16 * mm, hAlign="LEFT"))
    story += [Spacer(1, 6), _p("Academic Integrity Case Report", st["title"]),
              _p("Decision-support document · Academic Integrity AI Assistant", st["subtitle"]), Spacer(1, 8)]
    disclaimer = Table([[_p(DISCLAIMER, st["disclaimer"])]], colWidths=[174 * mm])
    disclaimer.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, PURPLE),
                                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f6eef6")),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [disclaimer, Spacer(1, 6)]

    a = case.assessment
    story.append(_p("1. Case identification", st["h1"]))
    story.append(_kv_table([
        ("Case reference", case.reference),
        ("Status", STATUS_LABELS.get(case.status, case.status)),
        ("Procedural stage", STAGE_LABELS.get(case.stage, case.stage)),
        ("Student", f"{case.student.full_name} ({case.student.student_number})"),
        ("Program", case.student.program),
        ("Reported by", case.created_by.full_name),
        ("Assigned officer", case.assigned_officer.full_name if case.assigned_officer else None),
        ("Report generated", f"{datetime.now(timezone.utc):%d %B %Y %H:%M} UTC by {generated_by}"),
    ], st))
    if case.is_sample or case.student.is_synthetic:
        story.append(_p("Sample/synthetic data – not a real student record.", st["small"]))

    story.append(_p("2. Assessment information", st["h1"]))
    story.append(_kv_table([
        ("Unit", f"{a.course.code}{' – ' + a.course.title if a.course.title else ''}"),
        ("Assessment", f"{a.name} ({a.assessment_type})"),
        ("Submission date", case.submission_date.strftime("%d %B %Y") if case.submission_date else None),
        ("AI-use conditions", AI_CONDITION_LABELS.get(a.ai_use_condition, a.ai_use_condition)
         + (f" – {a.ai_use_details}" if a.ai_use_details else "")),
        ("Concern categories", ", ".join(CATEGORY_LABELS.get(c, c) for c in case.category_values)),
    ], st))

    story.append(_p("3. Educator observations", st["h1"]))
    story.append(_p(case.educator_observations or "None recorded.", st["body"]))
    if case.student_discussion_notes:
        story += [_p("Documented discussion with the student", st["h2"]), _p(case.student_discussion_notes, st["body"])]
    if case.student_ai_declaration:
        story += [_p("Student AI-use declaration (as recorded)", st["h2"]), _p(case.student_ai_declaration, st["body"])]

    story.append(_p("4. Evidence summary", st["h1"]))
    story.append(_grid(["File", "Type of evidence", "Processing", "SHA-256 (first 16)"],
                       [[e.original_filename, e.evidence_role.replace("_", " "), e.processing_status, e.sha256[:16]]
                        for e in case.evidence] or [["No evidence uploaded", "", "", ""]],
                       [55 * mm, 50 * mm, 25 * mm, 44 * mm], st))

    report = analysis.report if analysis and analysis.report else None
    story.append(_p("5. AI analysis", st["h1"]))
    if not report:
        story.append(_p("No completed AI analysis is available for this case.", st["body"]))
    else:
        story.append(_p(f"Analysis #{analysis.id} completed {analysis.completed_at:%d %B %Y %H:%M} UTC · "
                        f"generator: {report.get('generated_by')}", st["small"]))
        story.append(_p(report["case_overview"], st["body"]))
        story.append(_p("Potential concerns by category", st["h2"]))
        story.append(_grid(["Category", "Indicator strength", "Summary", "Findings / Policy"],
                           [[c["label"], c["indicator_strength"].replace("_", " "), c["summary"],
                             ", ".join(c["supporting_finding_keys"] + c["policy_keys"])]
                            for c in report["category_assessments"]],
                           [32 * mm, 24 * mm, 90 * mm, 28 * mm], st))
        story.append(_p("Findings and highlighted evidence", st["h2"]))
        for f in analysis.findings:
            block = [_p(f"{f.finding_key} · {f.title}", st["h2"]),
                     _p(f"{BASIS_LABELS.get(f.evidence_basis, f.evidence_basis)} · {f.severity} · "
                        f"{CATEGORY_LABELS.get(f.category, f.category)}", st["small"]),
                     _p(f.detail, st["body"])]
            for ref in f.evidence_refs[:3]:
                block.append(_p(f"“{ref.get('excerpt', '')[:400]}” — {ref.get('filename')}", st["quote"]))
                if ref.get("comparison_excerpt"):
                    block.append(_p(f"Matches: “{ref['comparison_excerpt'][:300]}” — {ref.get('comparison_filename')}",
                                    st["quote"]))
            story.append(KeepTogether(block))
        story.append(_p("Observations", st["h2"]))
        story.append(_grid(["Basis", "Statement", "Findings"],
                           [[BASIS_LABELS.get(o["basis"], o["basis"]), o["statement"], ", ".join(o["finding_keys"])]
                            for o in report["observations"]], [32 * mm, 122 * mm, 20 * mm], st))
        story.append(_p("Alternative explanations", st["h2"]))
        for alt in report["alternative_explanations"]:
            story.append(_p(f"• {alt['explanation']} ({', '.join(alt['finding_keys'])})", st["body"]))

        story.append(_p("6. Potential policy relevance and references", st["h1"]))
        story.append(_p("The sections below were retrieved from the policy knowledge base as potentially relevant. "
                        "Their relevance must be confirmed by the reviewer.", st["small"]))
        cites = (analysis.engine_results or {}).get("citations", [])
        for c in cites:
            head = f"[{c['key']}] {c['policy_title']}" + (f" ({c['policy_code']})" if c.get("policy_code") else "") \
                + f", version {c['version_label']}"
            loc = ", ".join(filter(None, [c.get("section"), c.get("clause"),
                                          f"p. {c['page']}" if c.get("page") else None]))
            story.append(KeepTogether([_p(head, st["h2"]), _p(loc, st["small"]),
                                       _p(c["excerpt"][:900], st["quote"]),
                                       _p(c.get("source_url") or "", st["small"])]))

        story.append(_p("7. Limitations, uncertainty and missing information", st["h1"]))
        conf = report["confidence"]
        story.append(_p(f"Confidence: {conf['level']}. {conf['rationale']}", st["body"]))
        for item in report["limitations"]:
            story.append(_p(f"• {item}", st["body"]))
        if report["missing_information"]:
            story.append(_p("Missing information", st["h2"]))
            for item in report["missing_information"]:
                story.append(_p(f"• {item}", st["body"]))
        story.append(_p("Suggested next steps for the educator", st["h2"]))
        for item in report["next_steps"]:
            story.append(_p(f"• {item}", st["body"]))

    story.append(PageBreak())
    story.append(_p("8. Human review", st["h1"]))
    story.append(_p("To be completed by the reviewing staff member. Automated findings must be checked against the "
                    "original evidence and the student's response.", st["small"]))
    story.append(_kv_table([("Reviewed by", ""), ("Date", ""), ("Findings checked against evidence", "[ ] Yes  [ ] No"),
                            ("Student given opportunity to respond", "[ ] Yes  [ ] No  [ ] Not yet"), ("Notes", "\n\n\n")],
                           st))
    story.append(_p("9. Officer comments", st["h1"]))
    if comments:
        for c in comments:
            story.append(_p(f"{c.author.full_name} · {c.created_at:%d %b %Y %H:%M} · "
                            f"{'Officers only' if c.visibility == 'officers_only' else 'Shared'}", st["small"]))
            story.append(_p(c.body, st["body"]))
    else:
        story.append(_p("No comments recorded.", st["body"]))
    story.append(_p("Status history", st["h2"]))
    story.append(_grid(["Date", "From", "To", "By", "Note"],
                       [[h.created_at.strftime("%d %b %Y %H:%M"), STATUS_LABELS.get(h.from_status, h.from_status or "—"),
                         STATUS_LABELS.get(h.to_status, h.to_status), h.changed_by.full_name, h.note or ""]
                        for h in history] or [["—", "", "", "", ""]],
                       [26 * mm, 30 * mm, 30 * mm, 32 * mm, 56 * mm], st))

    story.append(_p("10. Decision (authorised personnel only)", st["h1"]))
    if case.outcome:
        story.append(_kv_table([
            ("Outcome", OUTCOME_LABELS.get(case.outcome, case.outcome)),
            ("Decision rationale", case.outcome_rationale),
            ("Actions recorded", case.outcome_actions),
            ("Decided by", case.decided_by.full_name if case.decided_by else None),
            ("Date", case.decided_at.strftime("%d %B %Y") if case.decided_at else None),
        ], st))
    else:
        story.append(_kv_table([("Outcome", ""), ("Decision rationale", "\n\n\n"), ("Authorised decision-maker", ""),
                                ("Signature / date", "")], st))
    story += [Spacer(1, 10), disclaimer]

    deco = _decorate(case.reference)
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()
