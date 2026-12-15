"""Unit-of-work port exposing transaction boundaries and repositories."""

from __future__ import annotations

from types import TracebackType
from typing import Protocol, Self

from idpp.application.ports.intake import IntakeAttemptRepository, RunOutcomeRepository


class UnitOfWork(Protocol):
    @property
    def intake_attempts(self) -> IntakeAttemptRepository: ...

    @property
    def run_outcomes(self) -> RunOutcomeRepository: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
