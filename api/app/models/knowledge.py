import uuid
from datetime import date

from sqlalchemy import REAL, Computed, Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk


class KnowledgeDocument(UUIDPk, Timestamps, Base):
    """Shared reference table (not shop-scoped): one official GST document loaded for the assistant."""

    __tablename__ = "knowledge_documents"

    file: Mapped[str] = mapped_column(String(200), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(200))
    published: Mapped[date] = mapped_column(Date)
    url: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    chunks: Mapped[list["KnowledgeChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan", passive_deletes=True)


class KnowledgeChunk(UUIDPk, Base):
    """One retrievable passage (~1,200 characters) of a document, with its embedding (null when stored without AI)."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (Index("ix_knowledge_chunks_tsv", "tsv", postgresql_using="gin"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    ord: Mapped[int] = mapped_column(Integer)
    page: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    # Unit-length vector from the embedding model. A plain array: at a few hundred passages, exact search in numpy
    # takes well under a millisecond. shortcut: move to pgvector with an HNSW index past ~50,000 passages.
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(REAL))
    # Keyword search: Postgres full-text vector of the passage (stemmed English), computed by Postgres on write.
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed("to_tsvector('english', content)", persisted=True))
    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")
