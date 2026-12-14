"""Validated structure of an AI analysis report. Every claim references engine finding keys (F#) and/or
retrieved policy citation keys (P#) so that it is traceable to evidence."""

from typing import Literal

from pydantic import BaseModel, Field

Basis = Literal["verified_observation", "possible_interpretation", "unsupported_assumption"]
Strength = Literal["no_indicators_found", "limited", "moderate", "substantial"]


class EvidenceSummaryItem(BaseModel):
    evidence_file_id: int
    filename: str
    role: str
    summary: str


class CategoryAssessment(BaseModel):
    category: str
    label: str
    raised_by_educator: bool
    indicator_strength: Strength
    summary: str
    supporting_finding_keys: list[str] = Field(default_factory=list)
    policy_keys: list[str] = Field(default_factory=list)


class Observation(BaseModel):
    statement: str
    basis: Basis
    finding_keys: list[str] = Field(default_factory=list)


class PolicyReference(BaseModel):
    key: str
    relevance: str


class AlternativeExplanation(BaseModel):
    explanation: str
    finding_keys: list[str] = Field(default_factory=list)


class Confidence(BaseModel):
    level: Literal["low", "moderate", "high"]
    rationale: str


class AnalysisReport(BaseModel):
    case_overview: str
    evidence_summary: list[EvidenceSummaryItem]
    category_assessments: list[CategoryAssessment]
    observations: list[Observation]
    policy_references: list[PolicyReference]
    alternative_explanations: list[AlternativeExplanation]
    missing_information: list[str]
    confidence: Confidence
    limitations: list[str]
    next_steps: list[str]
    generated_by: str = ""
    validation_notes: list[str] = Field(default_factory=list)
