import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import decode_token
from app.db import get_db, scope_session
from app.models import Shop, User

DbSession = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class Ctx:
    """The signed-in user and their shop. ``db`` is already scoped to ``shop_id``."""

    db: Session
    user: User
    shop: Shop

    @property
    def shop_id(self) -> uuid.UUID:
        return self.shop.id


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")


def get_ctx(request: Request, db: DbSession) -> Ctx:
    token = request.cookies.get(get_settings().cookie_name)
    claims = decode_token(token) if token else None
    if not claims:
        raise _unauthorized()
    try:
        user_id = uuid.UUID(claims["sub"])
        shop_id = uuid.UUID(claims["shop"])
    except (ValueError, KeyError):
        raise _unauthorized() from None

    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_active
        or user.shop_id != shop_id
        or user.token_version != claims.get("ver", 0)
    ):
        raise _unauthorized()

    scope_session(db, shop_id)
    return Ctx(db=db, user=user, shop=user.shop)


CurrentCtx = Annotated[Ctx, Depends(get_ctx)]


def require_owner(ctx: CurrentCtx) -> Ctx:
    if ctx.user.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the shop owner can do this")
    return ctx


OwnerCtx = Annotated[Ctx, Depends(require_owner)]
