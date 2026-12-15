"""SQLAlchemy unit of work with explicit transaction boundaries."""

from __future__ import annotations

from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from idpp.infrastructure.persistence.intake import (
    SqlAlchemyIntakeAttemptRepository,
    SqlAlchemyRunOutcomeRepository,
)
from idpp.infrastructure.persistence.rollback import (
    discard_rollback_cleanups,
    run_rollback_cleanups,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    def __enter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("Unit of work is already active.")
        self._session = self._session_factory()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        session = self._require_session()
        try:
            if exc_type is None:
                try:
                    self.commit()
                except BaseException:
                    self.rollback()
                    raise
            else:
                self.rollback()
        finally:
            discard_rollback_cleanups(session)
            session.close()
            self._session = None

    @property
    def session(self) -> Session:
        return self._require_session()

    @property
    def intake_attempts(self) -> SqlAlchemyIntakeAttemptRepository:
        return SqlAlchemyIntakeAttemptRepository(self._require_session())

    @property
    def run_outcomes(self) -> SqlAlchemyRunOutcomeRepository:
        return SqlAlchemyRunOutcomeRepository(self._require_session())

    def commit(self) -> None:
        self._require_session().commit()

    def rollback(self) -> None:
        session = self._require_session()
        try:
            session.rollback()
        finally:
            run_rollback_cleanups(session)

    def _require_session(self) -> Session:
        if self._session is None:
            raise RuntimeError("Unit of work has not been started.")
        return self._session
