
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentVersion
from app.repositories.document_repository import DocumentRepository


class DuplicateContentError(Exception):
    pass


class DocumentNotFoundError(Exception):
    pass


class DocumentManager:
    def __init__(self, db: Session):
        self.db = db
        self.repository = DocumentRepository(db)

    def create_document(
        self,
        display_name: str,
        doc_category: str,
        filename: str,
        storage_path: str,
        content_hash: str,
        file_size_bytes: int,
    ) -> tuple[Document, DocumentVersion]:

        self._check_duplicate_content(content_hash)

        document = self.repository.create_document(
            display_name=display_name,
            doc_category=doc_category,
        )

        version = self.repository.create_version(
            document_id=document.document_id,
            version_number=1,
            filename=filename,
            storage_path=storage_path,
            content_hash=content_hash,
            file_size_bytes=file_size_bytes,
        )

        self.db.commit()
        self.db.refresh(document)
        self.db.refresh(version)

        return document, version

    def add_version(
        self,
        document_id: str,
        filename: str,
        storage_path: str,
        content_hash: str,
        file_size_bytes: int,
    ) -> DocumentVersion:

        document = self.repository.get_document(document_id)

        if document is None:
            raise DocumentNotFoundError(
                f"Document not found: {document_id}"
            )

        self._check_duplicate_content(
            content_hash,
            document_id=document_id,
        )

        latest_version = self.repository.get_latest_version(document_id)
        next_version_number = (
            latest_version.version_number + 1
            if latest_version
            else 1
        )

        version = self.repository.create_version(
            document_id=document_id,
            version_number=next_version_number,
            filename=filename,
            storage_path=storage_path,
            content_hash=content_hash,
            file_size_bytes=file_size_bytes,
        )

        self.db.commit()
        self.db.refresh(version)

        return version

    def activate_version(self, version_id: str) -> DocumentVersion:

        version = self.repository.get_version(version_id)

        if version is None:
            raise DocumentNotFoundError(
                f"Version not found: {version_id}"
            )

        if version.status != "processing":
            raise ValueError(
                f"Cannot activate a version with status '{version.status}'."
            )

        current_active = self.repository.get_active_version(
            version.document_id
        )

        if current_active:
            self.repository.update_version_status(
                current_active,
                "archived",
            )

        self.repository.update_version_status(version, "active")

        self.db.commit()
        self.db.refresh(version)

        return version


    def mark_version_failed(self, version_id: str) -> DocumentVersion | None:

        version = self.repository.get_version(version_id)

        if version is None:
            return None

        if version.status != "processing":
            raise ValueError(
                f"Cannot mark version as failed from status '{version.status}'."
            )

        self.repository.update_version_status(
            version,
            "failed",
        )

        self.db.commit()
        self.db.refresh(version)

        return version


    def _check_duplicate_content(
        self,
        content_hash: str,
        document_id: str | None = None,
    ) -> None:

        duplicates = self.repository.find_duplicate_content(
            content_hash=content_hash,
            document_id=document_id,
        )

        if duplicates:
            raise DuplicateContentError(
                "This content has already been uploaded."
            )

    def get_active_version_ids(
        self,
        doc_categories: list[str] | None = None,
    ) -> list[str]:
        return self.repository.get_active_version_ids(
            doc_categories=doc_categories
        )
