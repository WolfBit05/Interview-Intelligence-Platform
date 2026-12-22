
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.database.database import get_db
from app.embeddings.encoder import generate_embeddings
from app.llm.groq_client import (
    generate_answer,
    understand_query_with_sources,
    resolve_explicit_sources,
)
from app.services.document_manager import DocumentManager
from app.vectorstore.qdrant_store import search_chunks

router = APIRouter()


class QueryRequest(BaseModel):
    question: str
    doc_category: str | None = None


def build_direct_response(answer: str) -> str:
    """
    Build a response matching the existing adaptive response contract.
    """

    return json.dumps({
        "response_type": "general",
        "presentation": "conversational",
        "answer": answer,
        "requirements": [],
        "summary": None,
        "recommendations": [],
    })


@router.post("/query")
def query_documents(
    request: QueryRequest,
    db=Depends(get_db),
):
    # 1. Understand the user's intent and resolve explicit sources.
    plan = understand_query_with_sources(request.question)

    explicit_sources = resolve_explicit_sources(
        request.question
    )

    # 2. Handle clarification before retrieval.
    if plan.needs_clarification:
        return {
            "question": request.question,
            "answer": build_direct_response(
                plan.clarification_question
                or "Could you clarify which document or information you mean?"
            ),
            "matches": [],
        }

    # 3. Handle general questions without document retrieval.
    if not plan.retrieval_required:
        answer = generate_answer(
            request.question,
            context="",
        )

        return {
            "question": request.question,
            "answer": answer,
            "matches": [],
        }

    # 4. Determine the source categories.
    # Explicit @ references take priority over the UI dropdown.
    if explicit_sources.explicit_categories:
        source_categories = explicit_sources.explicit_categories

    elif request.doc_category:
        source_categories = [request.doc_category]

    else:
        source_categories = plan.source_categories

    if not source_categories:
        return {
            "question": request.question,
            "answer": build_direct_response(
                "I couldn't determine which documents to search. "
                "Could you specify the source?"
            ),
            "matches": [],
        }

    # 5. Resolve active version IDs from SQLite.
    document_manager = DocumentManager(db)

    active_version_ids = document_manager.get_active_version_ids(
        doc_categories=source_categories
    )

    if not active_version_ids:
        return {
            "question": request.question,
            "answer": build_direct_response(
                "There are no active documents available "
                "in the selected source categories."
            ),
            "matches": [],
        }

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

        print(f"\nSubquery: {subquery}")

        for result in results:
            payload = result.payload

            print(
                f"Chunk {payload['chunk_id']} | "
                f"Score: {result.score:.3f} | "
                f"{payload['filename']}"
            )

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
        return {
            "question": request.question,
            "answer": build_direct_response(
                "I couldn't find enough relevant information "
                "in the active versions of the selected documents."
            ),
            "matches": [],
        }

    # 8. Build evidence and response matches.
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

    print("\n========== RETRIEVED CONTEXT ==========")
    print(context)
    print("========== END RETRIEVED CONTEXT ==========\n")

    # 9. Generate an answer using the original question and evidence.
    #temp
    print("DEBUG: Context characters:", len(context), flush=True)
    print("DEBUG: Context chunks:", len(unique_chunks), flush=True)
    answer = generate_answer(
        question=request.question,
        context=context,
        intent=plan.intent
    )

    return {
        "question": request.question,
        "answer": answer,
        "matches": matches,
    }
