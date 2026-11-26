import datetime as dt
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.api.deps import CurrentCtx
from app.chat.service import stream_reply
from app.core.rate_limit import RateLimiter
from app.llm import get_provider
from app.models import ChatMessage, ChatSession

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Per shop: bursts and a daily cap (each answer can use several model calls).
burst_limiter = RateLimiter(limit=20, window_seconds=10 * 60)
daily_limiter = RateLimiter(limit=200, window_seconds=24 * 3600)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    session_id: uuid.UUID | None = None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: dt.datetime
    updated_at: dt.datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant", "tool"]
    content: str
    tool_name: str | None
    created_at: dt.datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class ChatStatus(BaseModel):
    ai_enabled: bool


def _own_session(ctx: CurrentCtx, session_id: uuid.UUID) -> ChatSession:
    s = ctx.db.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == ctx.user.id))
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return s


@router.get("/status", response_model=ChatStatus)
def chat_status(ctx: CurrentCtx) -> ChatStatus:
    return ChatStatus(ai_enabled=get_provider() is not None)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(ctx: CurrentCtx) -> list[Any]:
    return list(
        ctx.db.scalars(
            select(ChatSession).where(ChatSession.user_id == ctx.user.id).order_by(ChatSession.updated_at.desc()).limit(50)
        )
    )


@router.get("/sessions/{session_id}", response_model=SessionDetail)
def session_detail(session_id: uuid.UUID, ctx: CurrentCtx) -> SessionDetail:
    s = _own_session(ctx, session_id)
    msgs = ctx.db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == s.id).order_by(ChatMessage.created_at, ChatMessage.id)
    ).all()
    return SessionDetail(
        id=s.id, title=s.title, created_at=s.created_at, updated_at=s.updated_at,
        messages=[MessageOut.model_validate(m) for m in msgs],
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: uuid.UUID, ctx: CurrentCtx) -> Response:
    ctx.db.delete(_own_session(ctx, session_id))
    ctx.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("", response_class=StreamingResponse)
def chat(body: ChatIn, ctx: CurrentCtx) -> StreamingResponse:
    """Answer one message as a server-sent-event stream: session → tool* → delta* → done | error."""
    if body.session_id:
        _own_session(ctx, body.session_id)  # 404 before streaming starts
    key = f"shop:{ctx.shop_id}"
    if burst_limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's a lot of questions at once — wait a few minutes.")
    if daily_limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Today's assistant limit for this shop is used up. Try again tomorrow.")
    burst_limiter.hit(key)
    daily_limiter.hit(key)
    return StreamingResponse(
        stream_reply(ctx.shop_id, ctx.user.id, body.session_id, body.message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
