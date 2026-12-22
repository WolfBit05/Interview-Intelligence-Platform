
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.models.document import Document, DocumentVersion


class DocumentRepository:
    """Database operations for documents and their versions."""

    def __init__(self, db: Session):
        self.db = db

    def create_document(
        self,
        display_name: str,
        doc_category: str,
    ) -> Document:
        document = Document(
            display_name=display_name,
            doc_category=doc_category,
        )
        self.db.add(document)
        self.db.flush()
        return document

    def get_document(self, document_id: str) -> Document | None:
        statement = (
            select(Document)
            .options(selectinload(Document.versions))
            .where(Document.document_id == document_id)
        )
        return self.db.scalar(statement)

    def list_documents(
        self,
        doc_category: str | None = None,
    ) -> list[Document]:
        statement = (
            select(Document)
            .options(selectinload(Document.versions))
            .order_by(desc(Document.updated_at))
        )

        if doc_category:
            statement = statement.where(
                Document.doc_category == doc_category
            )

        return list(self.db.scalars(statement).all())

    def get_version(self, version_id: str) -> DocumentVersion | None:
        return self.db.get(DocumentVersion, version_id)

    def get_latest_version(
        self,
        document_id: str,
    ) -> DocumentVersion | None:
        statement = (
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(desc(DocumentVersion.version_number))
            .limit(1)
        )
        return self.db.scalar(statement)

    def get_active_version(
        self,
        document_id: str,
    ) -> DocumentVersion | None:
        statement = select(DocumentVersion).where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.status == "active",
        )
        return self.db.scalar(statement)

    def find_duplicate_content(
        self,
        content_hash: str,
        document_id: str | None = None,
    ) -> list[DocumentVersion]:
        statement = select(DocumentVersion).where(
            DocumentVersion.content_hash == content_hash
        )

        if document_id:
            statement = statement.where(
                DocumentVersion.document_id == document_id
            )

        return list(self.db.scalars(statement).all())

    def create_version(
        self,
        document_id: str,
        version_number: int,
        filename: str,
        storage_path: str,
        content_hash: str,
        file_size_bytes: int,
    ) -> DocumentVersion:
        version = DocumentVersion(
            document_id=document_id,
            version_number=version_number,
            filename=filename,
            storage_path=storage_path,
            content_hash=content_hash,
            file_size_bytes=file_size_bytes,
            status="processing",
        )
        self.db.add(version)
        self.db.flush()
        return version

    def update_version_status(
        self,
        version: DocumentVersion,
        status: str,
    ) -> DocumentVersion:
        version.status = status
        self.db.flush()
        return version


    def get_active_version_ids(
        self,
        doc_categories: list[str] | None = None,
    ) -> list[str]:
        statement = (
            select(DocumentVersion.version_id)
            .join(
                Document,
                Document.document_id == DocumentVersion.document_id,
            )
            .where(DocumentVersion.status == "active")
        )

        if doc_categories is not None:
            if not doc_categories:
                return []

            statement = statement.where(
                Document.doc_category.in_(doc_categories)
            )

        return list(self.db.scalars(statement).all())
