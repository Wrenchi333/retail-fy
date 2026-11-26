import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ShopScoped, Timestamps, UpdatedAt, UUIDPk


class ChatSession(UUIDPk, ShopScoped, Timestamps, UpdatedAt, Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (Index("ix_chat_sessions_shop_user_updated", "shop_id", "user_id", "updated_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), default="New chat", server_default="New chat")


class ChatMessage(UUIDPk, ShopScoped, Timestamps, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant', 'tool')", name="role"),
        Index("ix_chat_messages_session_created", "session_id", "created_at"),
        Index("ix_chat_messages_shop_created", "shop_id", "created_at"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text, default="", server_default="")
    tool_name: Mapped[str | None] = mapped_column(String(64))
    tool_payload: Mapped[dict | None] = mapped_column(JSONB)
