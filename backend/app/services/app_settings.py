"""Administrator-editable runtime settings stored in the database.

Values marked `requires_verification` are placeholders that the University must confirm; the application
does not invent policy values such as retention periods or reporting deadlines.
"""

from sqlalchemy.orm import Session

from app.models import AppSetting

DEFAULTS: dict[str, dict] = {
    "max_upload_mb": {
        "value": {"value": 20}, "description": "Maximum size of a single evidence or policy upload (MB).",
        "requires_verification": False},
    "evidence_retention_days": {
        "value": {"value": None},
        "description": "Days after a case is closed before evidence files are purged. Leave empty to disable "
                       "purging. The value must be set according to the University's records-management "
                       "requirements (see the Records management section of the applicable procedures).",
        "requires_verification": True},
    "case_reference_prefix": {
        "value": {"value": "AIC"}, "description": "Prefix used when generating case references.",
        "requires_verification": False},
    "reporting_pathway_note": {
        "value": {"value": "Concerns are submitted for review by an Academic Integrity Officer within this "
                           "application. Confirm how this maps to the University's official reporting portal "
                           "before production use."},
        "description": "Guidance shown to educators when submitting a concern.",
        "requires_verification": True},
    "reference_verification_enabled": {
        "value": {"value": True},
        "description": "Check reference lists against Crossref metadata during analysis (sends reference text, "
                       "not student identifiers, to api.crossref.org).",
        "requires_verification": False},
    "official_reporting_portal_url": {
        "value": {"value": None}, "description": "Link to the University's official misconduct reporting portal.",
        "requires_verification": True},
}


def ensure_defaults(db: Session) -> None:
    for key, spec in DEFAULTS.items():
        if not db.get(AppSetting, key):
            db.add(AppSetting(key=key, value=spec["value"], description=spec["description"],
                              requires_verification=spec["requires_verification"]))
    db.commit()


def get_value(db: Session, key: str):
    row = db.get(AppSetting, key)
    if row is None:
        return DEFAULTS.get(key, {}).get("value", {}).get("value")
    return (row.value or {}).get("value")
