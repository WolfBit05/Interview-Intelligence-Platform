
from typing import Literal

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    classification: Literal[
        "direct",
        "related",
        "not_established"
    ]

    filename: str | None = None
    chunk_id: int | None = None

    description: str = Field(
        description="Evidence or explanation grounded in the retrieved source."
    )


class RequirementItem(BaseModel):
    id: int = Field(ge=1)

    requirement: str

    assessment: Literal[
        "identified",
        "partially_identified",
        "not_found",
        "satisfied",
        "partially_satisfied",
        "not_demonstrated"
    ] | None = None

    evidence: list[EvidenceItem] = Field(default_factory=list)

    explanation: str

    recommendation: str | None = None


class MatchSummary(BaseModel):
    total_requirements: int = Field(ge=0)
    satisfied: int = Field(ge=0)
    partially_satisfied: int = Field(ge=0)
    not_demonstrated: int = Field(ge=0)


class StructuredAnswer(BaseModel):
    response_type: Literal[
        "general",
        "requirements_analysis",
        "resume_comparison"
    ]

    presentation: Literal[
        "conversational",
        "structured",
        "summary"
    ]

    # Used for general answers and introductory/contextual explanations.
    answer: str | None = None

    # Used when the task involves analysing individual requirements.
    requirements: list[RequirementItem] = Field(default_factory=list)

    # Calculated by the backend, not trusted as an LLM-generated count.
    summary: MatchSummary | None = None

    recommendations: list[str] = Field(default_factory=list)
