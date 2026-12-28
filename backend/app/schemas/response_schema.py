from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    classification: Literal[
        "direct",
        "related",
        "not_established",
    ]

    # Nullable but required: keeps the JSON schema compatible with
    # strict structured-output providers that require every key.
    filename: str | None
    chunk_id: int | None

    description: str = Field(
        min_length=1,
        description="Evidence or explanation grounded in the retrieved source.",
    )


class RequirementItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(ge=1)
    requirement: str = Field(min_length=1)

    # Nullable but required in the generated JSON object.
    assessment: Literal[
        "identified",
        "partially_identified",
        "not_found",
        "satisfied",
        "partially_satisfied",
        "not_demonstrated",
    ] | None

    evidence: list[EvidenceItem]
    explanation: str = Field(min_length=1)
    recommendation: str | None


class MatchSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_requirements: int = Field(ge=0)
    satisfied: int = Field(ge=0)
    partially_satisfied: int = Field(ge=0)
    not_demonstrated: int = Field(ge=0)

    @model_validator(mode="after")
    def counts_must_not_exceed_total(self):
        assessed = (
            self.satisfied
            + self.partially_satisfied
            + self.not_demonstrated
        )
        if assessed > self.total_requirements:
            raise ValueError(
                "Assessed requirement counts cannot exceed total_requirements."
            )
        return self


class StructuredAnswer(BaseModel):
    """Canonical, validated answer contract returned by the query API."""

    model_config = ConfigDict(extra="forbid")

    response_type: Literal[
        "general",
        "requirements_analysis",
        "resume_comparison",
    ]

    presentation: Literal[
        "conversational",
        "structured",
        "summary",
    ]

    # All top-level keys are required; nullable fields explicitly use null.
    answer: str | None
    requirements: list[RequirementItem]
    summary: MatchSummary | None
    recommendations: list[str]

    @model_validator(mode="after")
    def validate_response_type_fields(self):
        if self.response_type == "general":
            if not self.answer or not self.answer.strip():
                raise ValueError("General responses require a non-empty answer.")
            if self.requirements:
                raise ValueError("General responses cannot contain requirements.")
            if self.summary is not None:
                raise ValueError("General responses cannot contain a match summary.")

        elif self.response_type == "requirements_analysis":
            allowed = {"identified", "partially_identified", "not_found", None}
            invalid = {
                item.assessment
                for item in self.requirements
                if item.assessment not in allowed
            }
            if invalid:
                raise ValueError(
                    "requirements_analysis contains an incompatible assessment."
                )
            if self.summary is not None:
                raise ValueError(
                    "requirements_analysis does not use a resume match summary."
                )

        elif self.response_type == "resume_comparison":
            allowed = {"satisfied", "partially_satisfied", "not_demonstrated", None}
            invalid = {
                item.assessment
                for item in self.requirements
                if item.assessment not in allowed
            }
            if invalid:
                raise ValueError(
                    "resume_comparison contains an incompatible assessment."
                )

        return self
