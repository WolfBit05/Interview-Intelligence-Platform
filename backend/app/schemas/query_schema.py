
from typing import Literal
from pydantic import BaseModel, ConfigDict


class QueryPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Literal[
        "general",
        "candidate_skill_assessment",
        "job_requirement_analysis",
        "resume_comparison",
        "project_analysis",
        "document_question",
        "interview_preparation",
    ]

    retrieval_required: bool

    source_categories: list[str]

    search_queries: list[str]

    needs_clarification: bool

    clarification_question: str | None
