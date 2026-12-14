from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.domain import AIUseCondition, CaseStatus, Category, EvidenceRole, Outcome, RoleName


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth / users ----------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role_name: str
    department: str | None
    is_active: bool
    last_login_at: datetime | None = None


class UserRef(ORM):
    id: int
    full_name: str


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    role: RoleName
    department: str | None = Field(default=None, max_length=160)
    password: str = Field(min_length=10, max_length=200)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: RoleName | None = None
    department: str | None = Field(default=None, max_length=160)
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=10, max_length=200)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


# ---------- Cases ----------
class CaseInput(BaseModel):
    student_number: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9\-]+$")
    student_name: str = Field(min_length=2, max_length=160)
    student_email: EmailStr | None = None
    program: str | None = Field(default=None, max_length=200)
    unit_code: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9]+$")
    unit_title: str | None = Field(default=None, max_length=200)
    assessment_name: str = Field(min_length=2, max_length=200)
    assessment_type: str = Field(min_length=2, max_length=80)
    submission_date: date | None = None
    assessment_instructions: str | None = Field(default=None, max_length=20000)
    ai_use_condition: AIUseCondition = AIUseCondition.NOT_SPECIFIED
    ai_use_details: str | None = Field(default=None, max_length=5000)
    categories: list[Category] = Field(default_factory=list, max_length=11)
    other_category_description: str | None = Field(default=None, max_length=255)
    educator_observations: str | None = Field(default=None, max_length=20000)
    student_ai_declaration: str | None = Field(default=None, max_length=10000)
    student_discussion_notes: str | None = Field(default=None, max_length=20000)

    @field_validator("unit_code")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("submission_date")
    @classmethod
    def not_future(cls, v: date | None) -> date | None:
        if v and v > date.today():
            raise ValueError("Submission date cannot be in the future.")
        return v


class CaseUpdate(CaseInput):
    pass


class StatusChange(BaseModel):
    status: CaseStatus
    note: str | None = Field(default=None, max_length=5000)


class AssignRequest(BaseModel):
    officer_id: int | None


class DecisionRequest(BaseModel):
    outcome: Outcome
    rationale: str = Field(min_length=10, max_length=20000)
    actions: str | None = Field(default=None, max_length=10000)
    confirm_human_review: bool

    @field_validator("confirm_human_review")
    @classmethod
    def must_confirm(cls, v: bool) -> bool:
        if not v:
            raise ValueError("You must confirm that the decision was made through human review under the "
                             "applicable procedure.")
        return v


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    visibility: str = Field(default="shared", pattern="^(shared|officers_only)$")


class EvidenceUpdate(BaseModel):
    evidence_role: EvidenceRole | None = None
    description: str | None = Field(default=None, max_length=500)


class SettingUpdate(BaseModel):
    value: str | int | bool | float | None


class ChatMessageIn(BaseModel):
    content: str = Field(min_length=2, max_length=4000)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class PolicySearch(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    include_superseded: bool = False
    k: int = Field(default=6, ge=1, le=20)
