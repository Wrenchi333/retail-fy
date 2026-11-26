"""Engine, sessions and the shop-isolation guard.

A session that has ``session.info["shop_id"]`` set (every request made by a signed-in user) is *scoped*:

* every ORM SELECT / UPDATE / DELETE on a :class:`ShopScoped` model gets ``WHERE shop_id = <current shop>``
  added automatically, so a forgotten filter cannot leak another shop's rows;
* new rows get ``shop_id`` filled in, and writing a row that belongs to another shop raises
  :class:`CrossShopWriteError`.

Raw SQL (``text()``) is not rewritten — analytics queries must bind ``shop_id`` themselves.
"""

import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import ORMExecuteState, Session, sessionmaker, with_loader_criteria

from app.config import get_settings
from app.models.base import ShopScoped

SHOP_KEY = "shop_id"


class CrossShopWriteError(PermissionError):
    pass


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def new_session(shop_id: uuid.UUID | None = None) -> Session:
    session = _session_factory()()
    if shop_id is not None:
        scope_session(session, shop_id)
    return session


def scope_session(session: Session, shop_id: uuid.UUID) -> None:
    session.info[SHOP_KEY] = shop_id


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards."""
    session = new_session()
    try:
        yield session
    finally:
        session.close()


@event.listens_for(Session, "do_orm_execute")
def _add_shop_filter(state: ORMExecuteState) -> None:
    shop_id = state.session.info.get(SHOP_KEY)
    if shop_id is None:
        return
    if state.is_select and (state.is_column_load or state.is_relationship_load):
        return  # already loading from a row that passed the filter
    if state.is_select or state.is_update or state.is_delete:
        state.statement = state.statement.options(
            with_loader_criteria(ShopScoped, lambda cls: cls.shop_id == shop_id, include_aliases=True)
        )


@event.listens_for(Session, "before_flush")
def _guard_writes(session: Session, flush_context, instances) -> None:
    shop_id = session.info.get(SHOP_KEY)
    if shop_id is None:
        return
    for obj in session.new:
        if isinstance(obj, ShopScoped):
            if obj.shop_id is None:
                obj.shop_id = shop_id
            elif obj.shop_id != shop_id:
                raise CrossShopWriteError(f"Refusing to create {type(obj).__name__} for another shop")
    for obj in list(session.dirty) + list(session.deleted):
        if isinstance(obj, ShopScoped) and obj.shop_id != shop_id:
            raise CrossShopWriteError(f"Refusing to modify {type(obj).__name__} of another shop")
