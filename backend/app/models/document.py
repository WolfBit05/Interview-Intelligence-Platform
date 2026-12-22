
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Integer,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    Index,
    Text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import text

from app.database.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Document(Base):
    """
    Represents a logical document.

    A document can have multiple uploaded versions.
    """

    __tablename__ = "documents"

    __table_args__ = (
        CheckConstraint(
            "doc_category IN "
            "('resume', 'job_description', 'technical_document', "
            "'project_documentation', 'other')",
            name="check_document_category"
        ),
    )

    document_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    display_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    doc_category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False
    )

    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True
    )


class DocumentVersion(Base):
    """
    Represents an individual uploaded version of a document.
    """

    __tablename__ = "document_versions"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_version_number"
        ),

        CheckConstraint(
            "version_number >= 1",
            name="check_version_number"
        ),

        CheckConstraint(
            "status IN ('processing', 'active', 'archived', 'failed')",
            name="check_version_status"
        ),

        # Only one active version per logical document.
        Index(
            "uq_one_active_version_per_document",
            "document_id",
            unique=True,
            sqlite_where=text("status = 'active'")
        ),
    )

    version_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    storage_path: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True
    )

    file_size_bytes: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="processing",
        nullable=False
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )

    document: Mapped["Document"] = relationship(
        back_populates="versions"
    )
