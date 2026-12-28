import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.database.database import get_db
from app.embeddings.encoder import generate_embeddings
from app.llm.groq_client import (
    generate_answer,
    understand_query_with_sources,
    resolve_explicit_sources,
)
from app.schemas.response_schema import MatchSummary, StructuredAnswer
from app.services.document_manager import DocumentManager
from app.vectorstore.qdrant_store import search_chunks

router = APIRouter()


class QueryRequest(BaseModel):
    question: str = Field(min_length=1)
    doc_category: str | None = None


class RetrievalMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float
    filename: str
    chunk_id: int
    text: str
    doc_category: str
    document_id: str
    version_id: str
    version_number: int


class QueryResponse(BaseModel):
    """Stable response envelope shared by every /query outcome."""

    question: str
    answer: StructuredAnswer
    matches: list[RetrievalMatch] = Field(default_factory=list)


def build_direct_response(answer: str) -> StructuredAnswer:
    """Create a validated general response for non-LLM outcomes."""
    return StructuredAnswer(
        response_type="general",
        presentation="conversational",
        answer=answer,
        requirements=[],
        summary=None,
        recommendations=[],
    )


def finalize_structured_answer(answer: StructuredAnswer) -> StructuredAnswer:
    """
    Calculate resume-comparison counts in the backend.

    The LLM is not trusted to calculate aggregate counts. Requirements
    with a null assessment remain included in total_requirements but
    are not included in any assessed-status count.
    """
    if answer.response_type != "resume_comparison":
        return answer

    assessments = [item.assessment for item in answer.requirements]

    answer.summary = MatchSummary(
        total_requirements=len(answer.requirements),
        satisfied=assessments.count("satisfied"),
        partially_satisfied=assessments.count("partially_satisfied"),
        not_demonstrated=assessments.count("not_demonstrated"),
    )
    return answer


def build_query_response(
    question: str,
    answer: StructuredAnswer,
    matches: list[dict] | None = None,
) -> QueryResponse:
    return QueryResponse(
        question=question,
        answer=finalize_structured_answer(answer),
        matches=matches or [],
    )


def expected_response_type(intent: str) -> str:
    """Keep the generated response type aligned with the query planner."""
    return {
        "job_requirement_analysis": "requirements_analysis",
        "candidate_skill_assessment": "general",
        "resume_comparison": "resume_comparison",
    }.get(intent, "general")


@router.post("/query", response_model=QueryResponse)
def query_documents(
    request: QueryRequest,
    db=Depends(get_db),
):
    # 1. Understand the user's intent and resolve explicit sources.
    plan = understand_query_with_sources(request.question)

    explicit_sources = resolve_explicit_sources(request.question)

    # 2. Handle clarification before retrieval.
    if plan.needs_clarification:
        return build_query_response(
            question=request.question,
            answer=build_direct_response(
                plan.clarification_question
                or "Could you clarify which document or information you mean?"
            ),
        )

    # 3. Handle general questions without document retrieval.
    if not plan.retrieval_required:
        try:
            answer = generate_answer(
                request.question,
                context="",
                intent=plan.intent,
            )
        except (ValueError, ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=502,
                detail="The answer service returned an invalid structured response.",
            ) from exc

        if answer.response_type != expected_response_type(plan.intent):
            raise HTTPException(
                status_code=502,
                detail="The answer service returned a response type inconsistent with the query plan.",
            )

        return build_query_response(request.question, answer)

    # 4. Determine the source categories.
    # Explicit @ references take priority over the UI dropdown.
    if explicit_sources.explicit_categories:
        source_categories = explicit_sources.explicit_categories
    elif request.doc_category:
        source_categories = [request.doc_category]
    else:
        source_categories = plan.source_categories

    if not source_categories:
        return build_query_response(
            request.question,
            build_direct_response(
                "I couldn't determine which documents to search. "
                "Could you specify the source?"
            ),
        )

    # Allow general-knowledge fallback only for automatically
    # selected retrieval in ordinary general questions.
    allow_general_fallback = (
        plan.intent == "general"
        and not explicit_sources.explicit_categories
        and not request.doc_category
    )

    # 5. Resolve active version IDs from SQLite.
    document_manager = DocumentManager(db)
    active_version_ids = document_manager.get_active_version_ids(
        doc_categories=source_categories
    )

    if not active_version_ids:
        if allow_general_fallback:
            try:
                answer = generate_answer(
                    request.question,
                    context="",
                    intent=plan.intent,
                )
            except (ValueError, ValidationError, json.JSONDecodeError) as exc:
                raise HTTPException(
                    status_code=502,
                    detail="The answer service returned an invalid structured response.",
                ) from exc

            if answer.response_type != expected_response_type(plan.intent):
                raise HTTPException(
                    status_code=502,
                    detail="The answer service returned a response type inconsistent with the query plan.",
                )

            return build_query_response(request.question, answer)

        return build_query_response(
            request.question,
            build_direct_response(
                "There are no active documents available "
                "in the selected source categories."
            ),
        )

    # 6. Retrieve using the query plan's search queries.
    search_queries = (
        plan.search_queries or [request.question]
    )[:4]

    unique_chunks = {}

    for subquery in search_queries:
        query_vector = generate_embeddings([subquery])[0]

        results = search_chunks(
            query_vector=query_vector,
            doc_category=source_categories,
            version_ids=active_version_ids,
            limit=8,
        )

        for result in results:
            payload = result.payload

            # Identify a chunk by its specific document version.
            key = (
                payload["version_id"],
                payload["chunk_id"],
            )

            # Keep the highest score if retrieved more than once.
            if (
                key not in unique_chunks
                or result.score > unique_chunks[key]["score"]
            ):
                unique_chunks[key] = {
                    "score": result.score,
                    "payload": payload,
                }

    # 7. Rank unique chunks.
    merged_results = sorted(
        unique_chunks.values(),
        key=lambda item: item["score"],
        reverse=True,
    )

    if not merged_results:
        if allow_general_fallback:
            try:
                answer = generate_answer(
                    request.question,
                    context="",
                    intent=plan.intent,
                )
            except (ValueError, ValidationError, json.JSONDecodeError) as exc:
                raise HTTPException(
                    status_code=502,
                    detail="The answer service returned an invalid structured response.",
                ) from exc

            if answer.response_type != expected_response_type(plan.intent):
                raise HTTPException(
                    status_code=502,
                    detail="The answer service returned a response type inconsistent with the query plan.",
                )

            return build_query_response(request.question, answer)

        return build_query_response(
            request.question,
            build_direct_response(
                "I couldn't find enough relevant information "
                "in the active versions of the selected documents."
            ),
        )

    # 8. Build evidence matches and LLM context.

    matches = []
    context_parts = []

    for item in merged_results:
        score = item["score"]
        payload = item["payload"]

        matches.append({
            "score": score,
            "filename": payload["filename"],
            "chunk_id": payload["chunk_id"],
            "text": payload["text"][:300],
            "doc_category": payload["doc_category"],
            "document_id": payload["document_id"],
            "version_id": payload["version_id"],
            "version_number": payload["version_number"],
        })

        context_parts.append(
            f"Source: {payload['filename']}\n"
            f"Category: {payload['doc_category']}\n"
            f"Version: {payload['version_number']}\n"
            f"Chunk: {payload['chunk_id']}\n\n"
            f"{payload['text']}\n\n"
            "----------------------------------------"
        )

    context = "\n\n".join(context_parts)

    # 9. Generate and validate the structured answer.
    try:
        answer = generate_answer(
            question=request.question,
            context=context,
            intent=plan.intent,
        )
    except (ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=502,
            detail="The answer service returned an invalid structured response.",
        ) from exc

    if answer.response_type != expected_response_type(plan.intent):
        raise HTTPException(
            status_code=502,
            detail="The answer service returned a response type inconsistent with the query plan.",
        )

    return build_query_response(request.question, answer, matches)
