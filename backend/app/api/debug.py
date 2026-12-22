
from fastapi import APIRouter, HTTPException
from qdrant_client.models import Filter, FieldCondition, MatchValue

from app.vectorstore import qdrant_store

router = APIRouter()


@router.get("/debug/vectors")
def vector_count():
    if qdrant_store.client is None:
        raise HTTPException(
            status_code=503,
            detail="Qdrant client is not initialized."
        )

    result = qdrant_store.client.count(
        collection_name=qdrant_store.COLLECTION
    )

    return {"points": result.count}


@router.get("/debug/version/{version_id}")
def version_vectors(version_id: str):
    if qdrant_store.client is None:
        raise HTTPException(
            status_code=503,
            detail="Qdrant client is not initialized."
        )

    points, _ = qdrant_store.client.scroll(
        collection_name=qdrant_store.COLLECTION,
        scroll_filter=Filter(
            must=[
                FieldCondition(
                    key="version_id",
                    match=MatchValue(value=version_id)
                )
            ]
        ),
        limit=20,
        with_payload=True,
        with_vectors=False
    )

    return {
        "count": len(points),
        "points": [
            {
                "id": str(point.id),
                "payload": point.payload
            }
            for point in points
        ]
    }
