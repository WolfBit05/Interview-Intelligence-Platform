
import hashlib
from collections import defaultdict
from pathlib import Path

import app.vectorstore.qdrant_store as store

from app.database.database import SessionLocal
from app.models.document import Document, DocumentVersion


UPLOAD_DIR = Path("app/uploads")

LEGACY_FILES = {
    "Applied_AI_Engineer_Gopalakrishna.pdf": {
        "display_name": "Applied AI Engineer Resume",
        "doc_category": "resume",
        "expected_chunks": 12,
    },
    "AI Engineer Job Description.docx": {
        "display_name": "AI Engineer Job Description",
        "doc_category": "job_description",
        "expected_chunks": 6,
    },
}


def calculate_file_metadata(path: Path):
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest(), path.stat().st_size


db = SessionLocal()
qdrant_updated = False
all_point_ids = []

try:
    # 1. Validate the SQLite registry is empty.
    existing_documents = db.query(Document).count()

    if existing_documents:
        raise RuntimeError(
            f"Registry is not empty: {existing_documents} documents found."
        )

    # 2. Initialize Qdrant and inspect existing points.
    store.initialize_qdrant()

    points_by_file = defaultdict(list)
    offset = None

    while True:
        points, next_offset = store.client.scroll(
            collection_name=store.COLLECTION,
            limit=500,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )

        for point in points:
            payload = point.payload or {}
            filename = payload.get("filename")

            if filename not in LEGACY_FILES:
                raise RuntimeError(
                    f"Unexpected legacy filename: {filename}"
                )

            if payload.get("document_id") or payload.get("version_id"):
                raise RuntimeError(
                    f"Point {point.id} already has version metadata."
                )

            points_by_file[filename].append(point)

        if next_offset is None:
            break

        offset = next_offset

    # 3. Validate files and chunk counts before modifying anything.
    file_metadata = {}

    for filename, config in LEGACY_FILES.items():
        path = UPLOAD_DIR / filename

        if not path.is_file():
            raise FileNotFoundError(path)

        actual_count = len(points_by_file[filename])

        if actual_count != config["expected_chunks"]:
            raise RuntimeError(
                f"{filename}: expected {config['expected_chunks']} "
                f"chunks, found {actual_count}."
            )

        for point in points_by_file[filename]:
            if (point.payload or {}).get("doc_category") != config["doc_category"]:
                raise RuntimeError(
                    f"Category mismatch in point {point.id}."
                )

        file_metadata[filename] = calculate_file_metadata(path)

    total_points = sum(len(points) for points in points_by_file.values())

    if total_points != 18:
        raise RuntimeError(
            f"Expected 18 legacy points, found {total_points}."
        )

    # 4. Register documents and active version 1 records in SQLite.
    qdrant_updates = []

    for filename, config in LEGACY_FILES.items():
        content_hash, file_size = file_metadata[filename]

        document = Document(
            display_name=config["display_name"],
            doc_category=config["doc_category"],
        )

        db.add(document)
        db.flush()

        version = DocumentVersion(
            document_id=document.document_id,
            version_number=1,
            filename=filename,
            storage_path=str((UPLOAD_DIR / filename).resolve()),
            content_hash=content_hash,
            file_size_bytes=file_size,
            status="active",
        )

        db.add(version)
        db.flush()

        point_ids = [
            str(point.id)
            for point in points_by_file[filename]
        ]

        qdrant_updates.append({
            "filename": filename,
            "point_ids": point_ids,
            "payload": {
                "document_id": document.document_id,
                "version_id": version.version_id,
                "version_number": 1,
            },
        })

        all_point_ids.extend(point_ids)

        print(
            f"Prepared {filename}: "
            f"document={document.document_id}, "
            f"version={version.version_id}"
        )

    # 5. Backfill Qdrant payloads.
    for update in qdrant_updates:
        store.client.set_payload(
            collection_name=store.COLLECTION,
            payload=update["payload"],
            points=update["point_ids"],
        )

    qdrant_updated = True

    # 6. Verify Qdrant metadata before committing SQLite.
    verified_ids = set()

    for update in qdrant_updates:
        points, _ = store.client.scroll(
            collection_name=store.COLLECTION,
            scroll_filter=None,
            limit=500,
            with_payload=True,
            with_vectors=False,
        )

        for point in points:
            if str(point.id) in update["point_ids"]:
                payload = point.payload or {}

                if (
                    payload.get("document_id") != update["payload"]["document_id"]
                    or payload.get("version_id") != update["payload"]["version_id"]
                    or payload.get("version_number") != 1
                ):
                    raise RuntimeError(
                        f"Metadata verification failed for point {point.id}."
                    )

                verified_ids.add(str(point.id))

    if len(verified_ids) != total_points:
        raise RuntimeError(
            f"Verified {len(verified_ids)} of {total_points} points."
        )

    # 7. Commit SQLite only after successful Qdrant verification.
    db.commit()

    print("\nLegacy migration successful.")
    print("Documents registered:", len(LEGACY_FILES))
    print("Qdrant points updated:", len(verified_ids))

except Exception:
    db.rollback()

    # Compensate for Qdrant changes if the migration fails.
    if qdrant_updated and all_point_ids:
        try:
            store.client.delete_payload(
                collection_name=store.COLLECTION,
                keys=[
                    "document_id",
                    "version_id",
                    "version_number",
                ],
                points=all_point_ids,
            )
            print("Qdrant metadata changes rolled back.")
        except Exception as cleanup_error:
            print("WARNING: Qdrant compensation failed:", cleanup_error)

    raise

finally:
    db.close()
    store.close_qdrant()
