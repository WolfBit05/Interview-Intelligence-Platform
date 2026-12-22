
import hashlib
import uuid

from pathlib import Path

from fastapi import (
    APIRouter,
    UploadFile,
    File,
    Form,
    Depends,
    HTTPException,
)

from sqlalchemy.orm import Session

from app.database.database import get_db

from app.services.ingestion import DocumentIngestion

from app.services.document_manager import (
    DocumentManager,
    DuplicateContentError,
)

from app.embeddings.encoder import generate_embeddings

from app.vectorstore.qdrant_store import (
    create_collection,
    insert_chunks,
    delete_chunks_by_version,
)


router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = BASE_DIR / "app" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_CATEGORIES = {
    "resume",
    "job_description",
    "technical_document",
    "project_documentation",
    "other",
}

ingestor = DocumentIngestion()


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    doc_category: str = Form(...),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required.",
        )

    original_filename = Path(file.filename).name
    suffix = Path(original_filename).suffix.lower()

    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(
            status_code=400,
            detail="Only PDF and DOCX files are supported.",
        )

    if doc_category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail="Invalid document category.",
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty.",
        )

    content_hash = hashlib.sha256(content).hexdigest()

    # Generate a server-controlled storage filename.
    storage_name = f"{uuid.uuid4().hex}{suffix}"
    storage_path = UPLOAD_DIR / storage_name

    storage_path.write_bytes(content)

    manager = DocumentManager(db)
    version = None

    try:
        # 1. Extract document text.
        text = ingestor.extract_text(str(storage_path))

        if not text.strip():
            raise ValueError(
                "No readable text found in the document."
            )

        # 2. Split text into chunks.
        chunks = ingestor.chunk_text(text)

        if not chunks:
            raise ValueError(
                "Document could not be divided into chunks."
            )

        # 3. Generate embeddings.
        vectors = generate_embeddings(chunks)

        # 4. Register document and its first version.
        document, version = manager.create_document(
            display_name=Path(original_filename).stem,
            doc_category=doc_category,
            filename=original_filename,
            storage_path=str(storage_path),
            content_hash=content_hash,
            file_size_bytes=len(content),
        )

        # 5. Insert chunks with document/version metadata.
        create_collection()

        insert_chunks(
            chunks=chunks,
            vectors=vectors,
            filename=original_filename,
            doc_category=doc_category,
            document_id=document.document_id,
            version_id=version.version_id,
            version_number=version.version_number,
        )

        # 6. Activate only after successful vector insertion.
        manager.activate_version(version.version_id)

        return {
            "message": "Document uploaded successfully.",
            "document_id": document.document_id,
            "version_id": version.version_id,
            "version_number": version.version_number,
            "status": "active",
            "filename": original_filename,
            "chars": len(text),
            "num_chunks": len(chunks),
            "vectors": len(vectors),
        }

    except DuplicateContentError as e:
        storage_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=409,
            detail=str(e),
        )

    except Exception as e:
        # Roll back any incomplete database transaction.
        db.rollback()

        if version is not None:

            # Check the persisted version status after rollback.
            try:
                db.refresh(version)
                current_status = version.status

            except Exception as refresh_error:
                db.rollback()
                current_status = None

                print(
                    "Warning: Could not verify version status:",
                    refresh_error,
                )

            if current_status == "processing":

                # Delete only this version's Qdrant vectors.
                try:
                    delete_chunks_by_version(version.version_id)

                except Exception as cleanup_error:
                    print(
                        "Warning: Qdrant cleanup failed:",
                        cleanup_error,
                    )

                # Mark the version as failed.
                try:
                    manager.mark_version_failed(version.version_id)

                except Exception as status_error:
                    db.rollback()

                    print(
                        "Warning: Could not mark version as failed:",
                        status_error,
                    )

            elif current_status is not None:
                print(
                    "Skipping Qdrant cleanup; version status is:",
                    current_status,
                )

        # Remove the uploaded file after failed ingestion.
        storage_path.unlink(missing_ok=True)

        if isinstance(e, ValueError):
            raise HTTPException(
                status_code=422,
                detail=str(e),
            )

        raise HTTPException(
            status_code=500,
            detail="Document ingestion failed.",
        )
