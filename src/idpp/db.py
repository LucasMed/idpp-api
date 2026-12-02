from __future__ import annotations

import logging
from collections.abc import Callable, Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    session = session_factory()
    try:
        with session.begin():
            yield session
    except BaseException:
        cleanups: list[Callable[[], None]] = session.info.pop("rollback_cleanups", [])
        for cleanup in reversed(cleanups):
            try:
                cleanup()
            except Exception:
                logger.exception("Could not clean up an object after transaction rollback.")
        raise
    finally:
        session.info.pop("rollback_cleanups", None)
        session.close()


DbSession = Annotated[Session, Depends(get_db, scope="function")]


def register_rollback_cleanup(session: Session, cleanup: Callable[[], None]) -> None:
    callbacks: list[Callable[[], None]] = session.info.setdefault("rollback_cleanups", [])
    callbacks.append(cleanup)
