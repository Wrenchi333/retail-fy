"""One chat turn: save the question, stream the model's answer as server-sent events, save the answer.

The generator opens its own shop-scoped DB session (the request's session may close before a stream finishes).
"""

import datetime as dt
import json
import logging
import threading
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import select

from app.chat import tools
from app.chat.prompt import system_prompt
from app.config import get_settings
from app.core.dates import today_ist
from app.db import new_session
from app.llm import LLMError, get_provider
from app.llm.base import ChatTurn
from app.models import ChatMessage, ChatSession, Shop

log = logging.getLogger(__name__)
HISTORY_MESSAGES = 20
MAX_TOOL_PAYLOAD = 6000  # characters of a tool result kept in the history table


_last_ts = dt.datetime.min.replace(tzinfo=dt.UTC)
_ts_lock = threading.Lock()


def _message(**fields) -> ChatMessage:
    # App-side timestamp: Postgres now() is per transaction, which would tie messages saved together.
    # Forced strictly increasing: the Windows clock ticks every ~1-15 ms, and a tie would sort by random UUID.
    global _last_ts
    with _ts_lock:
        _last_ts = max(dt.datetime.now(dt.UTC), _last_ts + dt.timedelta(microseconds=1))
        return ChatMessage(created_at=_last_ts, **fields)


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def title_from(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= 60 else t[:57].rstrip() + "…"


def get_or_create_session(db, user_id: uuid.UUID, session_id: uuid.UUID | None, first_message: str) -> ChatSession:
    if session_id:
        s = db.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id))
        if s is None:
            raise LookupError("Chat not found")
        return s
    s = ChatSession(user_id=user_id, title=title_from(first_message))
    db.add(s)
    db.flush()
    return s


def history(db, session_id: uuid.UUID) -> list[ChatTurn]:
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id, ChatMessage.role.in_(("user", "assistant")))
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id)
        .limit(HISTORY_MESSAGES)
    ).all()
    return [ChatTurn(r.role, r.content) for r in reversed(rows)]  # type: ignore[arg-type]


def stream_reply(shop_id: uuid.UUID, user_id: uuid.UUID, session_id: uuid.UUID | None, message: str) -> Iterator[str]:
    with new_session(shop_id) as db:
        try:
            chat = get_or_create_session(db, user_id, session_id, message)
        except LookupError:
            yield sse("error", {"message": "This chat no longer exists. Start a new one."})
            return
        db.add(_message(session_id=chat.id, role="user", content=message))
        chat.updated_at = dt.datetime.now(dt.UTC)
        db.commit()
        yield sse("session", {"id": str(chat.id), "title": chat.title})

        provider = get_provider()
        if provider is None:
            yield sse("error", {"message": "The assistant isn't set up on this server (no AI key)."})
            return

        shop = db.get(Shop, shop_id)
        today = today_ist()
        system = system_prompt(shop, get_settings().app_name, today)
        turns = history(db, chat.id)

        def run_tool(name: str, args: dict) -> Any:
            return tools.execute(db, shop_id, name, args, today)

        answer: list[str] = []
        saved = False
        try:
            for ev in provider.chat_stream(turns, system, tools.TOOLS, run_tool):
                if ev.type == "text":
                    answer.append(ev.text)
                    yield sse("delta", {"text": ev.text})
                elif ev.type == "tool_call":
                    yield sse("tool", {"name": ev.name, "label": tools.LABELS.get(ev.name or "", "Looking that up"), "status": "running"})
                elif ev.type == "tool_result":
                    payload = json.dumps({"args": ev.args, "result": ev.result}, ensure_ascii=False, default=str)
                    db.add(
                        _message(
                            session_id=chat.id,
                            role="tool",
                            tool_name=ev.name,
                            tool_payload=json.loads(payload) if len(payload) <= MAX_TOOL_PAYLOAD else {"args": ev.args, "result": "(truncated)"},
                        )
                    )
                    failed = isinstance(ev.result, dict) and "error" in ev.result
                    yield sse("tool", {"name": ev.name, "label": tools.LABELS.get(ev.name or "", "Looking that up"), "status": "error" if failed else "done"})
            text = "".join(answer).strip() or "Sorry, I couldn't put an answer together. Please try asking another way."
            msg = _message(session_id=chat.id, role="assistant", content=text)
            db.add(msg)
            chat.updated_at = dt.datetime.now(dt.UTC)
            db.commit()
            saved = True
            yield sse("done", {"message_id": str(msg.id), "model": getattr(provider, "last_model", None)})
        except LLMError as e:
            db.commit()  # keep tool records
            yield sse("error", {"message": e.message})
        except Exception:
            log.exception("Chat turn failed")
            db.rollback()
            yield sse("error", {"message": "Something went wrong. Please try again."})
        finally:
            if not saved and answer:
                # The browser stopped the stream or it broke midway: keep what was said.
                try:
                    db.add(_message(session_id=chat.id, role="assistant", content="".join(answer).strip() + " …"))
                    db.commit()
                except Exception:
                    log.exception("Could not save a partial answer")
                    db.rollback()
