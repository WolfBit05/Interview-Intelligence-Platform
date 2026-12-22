
from pathlib import Path
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    VectorParams,
    Distance,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
)


# Persistent Qdrant storage
BASE_DIR = Path(__file__).resolve().parents[2]
QDRANT_PATH = BASE_DIR / "qdrant_storage"

COLLECTION = "documents"

client = None


def initialize_qdrant():
    global client

    if client is None:
        client = QdrantClient(
            path=str(QDRANT_PATH)
        )

    create_collection()


def close_qdrant():
    global client

    if client is not None:
        client.close()
        client = None


def create_collection():

    collections = client.get_collections()

    names = [
        collection.name
        for collection in collections.collections
    ]

    if COLLECTION not in names:

        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(
                size=384,
                distance=Distance.COSINE
            )
        )


def insert_chunks(
    chunks,
    vectors,
    filename,
    doc_category,
    document_id=None,
    version_id=None,
    version_number=None,
):
    """
    Insert document chunks into Qdrant.

    Version metadata must be supplied together.
    The optional arguments temporarily preserve compatibility
    with the existing upload API during integration.
    """

    if len(chunks) != len(vectors):
        raise ValueError(
            "Number of chunks and vectors must match."
        )

    metadata_values = [
        document_id,
        version_id,
        version_number,
    ]

    if any(value is not None for value in metadata_values):
        if any(value is None for value in metadata_values):
            raise ValueError(
                "document_id, version_id, and version_number "
                "must be provided together."
            )

    points = []

    for i in range(len(chunks)):

        payload = {
            "text": chunks[i],
            "filename": filename,
            "chunk_id": i,
            "doc_category": doc_category,
        }

        if document_id is not None:
            payload.update({
                "document_id": document_id,
                "version_id": version_id,
                "version_number": version_number,
            })

        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vectors[i],
                payload=payload,
            )
        )

    client.upsert(
        collection_name=COLLECTION,
        points=points,
    )

    print(
        "Points after upload:",
        client.get_collection(COLLECTION).points_count,
    )

def delete_chunks_by_version(version_id: str):
    """
    Delete all Qdrant chunks belonging to a specific document version.

    This ensures partially or fully inserted chunks from a failed
    ingestion do not remain as orphaned vectors.
    """

    if not version_id:
        raise ValueError("version_id is required.")

    if client is None:
        raise RuntimeError("Qdrant client is not initialized.")

    client.delete(
        collection_name=COLLECTION,
        points_selector=Filter(
            must=[
                FieldCondition(
                    key="version_id",
                    match=MatchValue(value=version_id),
                )
            ]
        ),
        wait=True,
    )

def search_chunks(
    query_vector,
    doc_category=None,
    limit=8,
    version_ids=None,
):
    """
    Search Qdrant using optional category and version filters.

    SQLite determines which version IDs are active.
    Pass those IDs here to prevent retrieval from archived versions.
    """

    conditions = []

    # Category filtering
    if isinstance(doc_category, str):
        categories = [doc_category]

    elif doc_category is not None:
        categories = list(set(doc_category))

    else:
        categories = None

    if categories is not None:

        if not categories:
            return []

        conditions.append(
            FieldCondition(
                key="doc_category",
                match=MatchAny(any=categories),
            )
        )

    # Version filtering
    if version_ids is not None:

        if isinstance(version_ids, str):
            version_ids = [version_ids]

        else:
            version_ids = list(set(version_ids))

        if not version_ids:
            return []

        conditions.append(
            FieldCondition(
                key="version_id",
                match=MatchAny(any=version_ids),
            )
        )

    query_filter = (
        Filter(must=conditions)
        if conditions
        else None
    )

    results = client.query_points(
        collection_name=COLLECTION,
        query=query_vector,
        limit=limit,
        with_payload=True,
        query_filter=query_filter,
    )

    print(
        "Qdrant returned points:",
        len(results.points),
    )

    return results.points
