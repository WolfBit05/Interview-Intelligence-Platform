from fastapi import APIRouter

from pydantic import BaseModel

from app.embeddings.encoder import (
    generate_embeddings
)

from app.vectorstore.qdrant_store import (
    search_chunks
)

from app.llm.groq_client import (
    generate_answer,
    decompose_query
)

router = APIRouter()

class QueryRequest(BaseModel):
    question: str
    doc_category: str | None = None



@router.post("/query")
def query_documents(request: QueryRequest):
    subqueries = decompose_query(request.question)

    # Keep retrieval bounded if the LLM returns too many queries.
    subqueries = (subqueries or [request.question])[:4]

    unique_chunks = {}

    for subquery in subqueries:
        query_vector = generate_embeddings([subquery])[0]

        results = search_chunks(
            query_vector,
            request.doc_category,
            limit=8
        )
        #temp
        print(f"\nSubquery: {subquery}")

        for result in results:
            print(
                f"Chunk {result.payload['chunk_id']} | "
                f"Score: {result.score:.3f} | "
                f"{result.payload['text'][:100]}"
            )

        for result in results:
            payload = result.payload
            key = (payload["filename"], payload["chunk_id"])

            # Keep the highest score if a chunk appears more than once.
            if (
                key not in unique_chunks
                or result.score > unique_chunks[key]["score"]
            ):
                unique_chunks[key] = {
                    "score": result.score,
                    "payload": payload
                }

    # Rank unique chunks by their best retrieval score.
    merged_results = sorted(
        unique_chunks.values(),
        key=lambda item: item["score"],
        reverse=True
    )

    if not merged_results:
        return {
            "question": request.question,
            "answer": (
                "No relevant information was found "
                "in the selected documents."
            ),
            "matches": []
        }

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
            "doc_category": payload["doc_category"]
        })

        context_parts.append(
            f"Source: {payload['filename']}\n"
            f"Category: {payload['doc_category']}\n"
            f"Chunk: {payload['chunk_id']}\n\n"
            f"{payload['text']}\n\n"
            "----------------------------------------"
        )

    context = "\n\n".join(context_parts)

    # Answer the original question using the merged evidence.
    answer = generate_answer(request.question, context)

    return {
        "question": request.question,
        "answer": answer,
        "matches": matches
    }
