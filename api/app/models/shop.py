import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, ShopScoped, Timestamps, UpdatedAt, UUIDPk


class Shop(UUIDPk, Timestamps, UpdatedAt, Base):
    __tablename__ = "shops"

    name: Mapped[str] = mapped_column(String(120))
    legal_name: Mapped[str | None] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    state_code: Mapped[str] = mapped_column(String(2))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(20))

    users: Mapped[list["User"]] = relationship(back_populates="shop")


class User(UUIDPk, ShopScoped, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'staff')", name="role"),
        CheckConstraint("email = lower(email)", name="email_lower"),
        Index("uq_users_email", "email", unique=True),
        Index("ix_users_shop_id", "shop_id"),
    )

    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(10), default="owner", server_default="owner")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Bump to invalidate every issued token for this user (e.g. on password change).
    token_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Two-step login (app/core/totp.py). The secret is stored at setup and only asked for once totp_enabled is true.
    # shortcut: the secret is stored as is, not encrypted; encrypt it with a separate key if the app holds real shops.
    totp_secret: Mapped[str | None] = mapped_column(String(32))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    totp_last_step: Mapped[int | None]  # the last code's time step, so a code can't be used twice
    backup_code_hashes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list, server_default=text("'{}'"))

    shop: Mapped[Shop] = relationship(back_populates="users")
