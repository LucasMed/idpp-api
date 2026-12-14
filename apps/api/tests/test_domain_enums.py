from __future__ import annotations

import subprocess
import sys

from idpp import models
from idpp.domain import enums as domain_enums

DOMAIN_ENUM_NAMES = (
    "UserRole",
    "ActorType",
    "ProcessingRunKind",
    "ProcessingRunStatus",
    "IntakeChannel",
    "IntakeStage",
    "IntakeAttemptStatus",
    "ProcessingIssueStage",
    "ProcessingIssueSeverity",
    "ReviewCaseStatus",
    "ReviewPriority",
)


def test_domain_enums_import_without_framework_or_persistence() -> None:
    script = (
        "import sys\n"
        "import idpp.domain.enums\n"
        "forbidden = {'sqlalchemy', 'fastapi'}\n"
        "loaded = sorted(forbidden & {name.split('.')[0] for name in sys.modules})\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_models_reexport_domain_enums() -> None:
    for name in DOMAIN_ENUM_NAMES:
        assert getattr(models, name) is getattr(domain_enums, name), name

    assert models.role_code is domain_enums.role_code
    assert models.enum_values is domain_enums.enum_values
