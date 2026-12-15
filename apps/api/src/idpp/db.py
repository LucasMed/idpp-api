from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from idpp.infrastructure.persistence.rollback import (
    discard_rollback_cleanups,
    register_rollback_cleanup,
    run_rollback_cleanups,
)

__all__ = [
    "Base",
    "DbSession",
    "build_engine",
    "build_session_factory",
    "get_db",
    "register_rollback_cleanup",
]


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
        run_rollback_cleanups(session)
        raise
    finally:
        discard_rollback_cleanups(session)
        session.close()


DbSession = Annotated[Session, Depends(get_db, scope="function")]
