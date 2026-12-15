from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest

from idpp.application.actors import AuthenticatedActor, SystemActor
from idpp.application.ports import SessionRecord
from idpp.application.use_cases.accounts import (
    AdministratorPasswordRequired,
    CreateUser,
    ResetPassword,
    RevokeSessions,
    UpdateUser,
)
from idpp.application.use_cases.roles import CreateRole, UpdateRole
from idpp.domain.accounts import (
    Account,
    LastActiveAdministrator,
    UsernameAlreadyExists,
    UserNotFound,
)
from idpp.domain.enums import UserRole, role_code
from idpp.domain.roles import (
    AdminRoleCannotBeDeactivated,
    AdminRoleMustRetainRolesManage,
    CustomRoleCannotManageRoles,
    InactiveRole,
    InvalidPermissionCodes,
    OnlyAdminMayManageRoles,
    Role,
    RoleAssignmentForbidden,
    RoleConflict,
    RoleHasActiveAssignments,
    RoleNotFound,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
CATALOG = frozenset(
    {"documents:read_all", "review_cases:read", "documents:correct", "roles:manage"}
)
ALL_PERMISSIONS = frozenset(
    {
        "documents:read_all",
        "review_cases:read",
        "documents:correct",
        "roles:manage",
        "users:read",
        "users:manage",
    }
)


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class FakePasswordHasher:
    def __init__(self) -> None:
        self.hashes: list[str] = []

    def hash(self, password: str) -> str:
        self.hashes.append(password)
        if not password:
            raise ValueError("Password must contain between 1 and 1024 UTF-8 bytes.")
        return f"hashed:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        return password_hash == f"hashed:{password}"

    def dummy_hash(self) -> str:
        return "dummy-hash"


class FakePasswordGenerator:
    def __init__(self, value: str = "generated-temp-password") -> None:
        self.value = value
        self.calls = 0

    def generate(self) -> str:
        self.calls += 1
        return self.value


class FakeAccountRepository:
    def __init__(self, *accounts: Account) -> None:
        self.accounts: dict[UUID, Account] = {account.id: account for account in accounts}
        self.created: list[Account] = []
        self.saved: list[Account] = []
        self.admin_id_queries: list[bool] = []

    def get_by_id(self, user_id: UUID) -> Account | None:
        return self.accounts.get(user_id)

    def username_taken(
        self,
        username_normalized: str,
        *,
        exclude_user_id: UUID | None = None,
    ) -> bool:
        return any(
            account.username_normalized == username_normalized and account.id != exclude_user_id
            for account in self.accounts.values()
        )

    def list_active_administrator_ids(self, *, for_update: bool) -> list[UUID]:
        self.admin_id_queries.append(for_update)
        return sorted(
            account.id
            for account in self.accounts.values()
            if account.role == "admin" and account.is_active
        )

    def create(self, account: Account) -> Account:
        if self.username_taken(account.username_normalized):
            raise UsernameAlreadyExists
        self.accounts[account.id] = account
        self.created.append(account)
        return account

    def save(self, account: Account) -> Account:
        if account.id not in self.accounts:
            raise UserNotFound
        if self.username_taken(account.username_normalized, exclude_user_id=account.id):
            raise UsernameAlreadyExists
        self.accounts[account.id] = account
        self.saved.append(account)
        return account


class FakeRoleRepository:
    def __init__(
        self,
        *roles: Role,
        catalog: frozenset[str] = CATALOG,
        active_assignments: set[str] | None = None,
    ) -> None:
        self.roles: dict[str, Role] = {role.code: replace(role) for role in roles}
        self.catalog = catalog
        self.active_assignments = active_assignments or set()
        self.created: list[Role] = []
        self.saved: list[Role] = []

    def get_for_update(self, code: str) -> Role | None:
        role = self.roles.get(code)
        return replace(role) if role is not None else None

    def get_by_code_or_name(self, code: str, name: str) -> Role | None:
        for role in self.roles.values():
            if role.code == code or role.name == name:
                return replace(role)
        return None

    def role_name_exists(self, name: str, *, exclude_code: str) -> bool:
        return any(role.name == name and role.code != exclude_code for role in self.roles.values())

    def find_existing_permission_codes(self, codes: Sequence[str]) -> frozenset[str]:
        return frozenset(code for code in codes if code in self.catalog)

    def has_active_user_assigned(self, role_code: str) -> bool:
        return role_code in self.active_assignments

    def create(self, role: Role) -> Role:
        if self.get_by_code_or_name(role.code, role.name) is not None:
            raise RoleConflict("A role with this code or name already exists.")
        stored = replace(role)
        self.roles[stored.code] = stored
        self.created.append(stored)
        return replace(stored)

    def save(self, role: Role) -> Role:
        if role.code not in self.roles:
            raise RoleNotFound
        stored = replace(role)
        self.roles[stored.code] = stored
        self.saved.append(stored)
        return replace(stored)


class FakeSessionRepository:
    def __init__(self) -> None:
        self.revoked: list[tuple[UUID, datetime]] = []

    def create(
        self,
        *,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> SessionRecord:
        raise NotImplementedError

    def find_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        raise NotImplementedError

    def get(self, session_id: UUID) -> SessionRecord | None:
        raise NotImplementedError

    def revoke(self, session_id: UUID, revoked_at: datetime) -> None:
        raise NotImplementedError

    def revoke_all_for_user(self, user_id: UUID, revoked_at: datetime) -> None:
        self.revoked.append((user_id, revoked_at))


class FakePermissionRepository:
    def __init__(self, permissions: dict[str, frozenset[str]] | None = None) -> None:
        self._permissions = permissions if permissions is not None else {"admin": ALL_PERMISSIONS}

    def permissions_for_role(self, role: UserRole | str) -> frozenset[str]:
        return self._permissions.get(role_code(role), frozenset[str]())


class FakeAuditLog:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def record(
        self,
        *,
        actor: AuthenticatedActor | SystemActor,
        event_type: str,
        target_type: str,
        target_id: UUID,
        details: dict[str, object],
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "event_type": event_type,
                "target_type": target_type,
                "target_id": target_id,
                "details": details,
            }
        )


def _role(
    *,
    code: str = "reviewer",
    name: str = "Reviewer",
    description: str | None = None,
    is_system: bool = True,
    is_active: bool = True,
    permission_codes: frozenset[str] = frozenset(),
) -> Role:
    return Role(
        code=code,
        name=name,
        description=description,
        is_system=is_system,
        is_active=is_active,
        permission_codes=permission_codes,
    )


def _account(
    *,
    username: str = "alice",
    role: str = "reviewer",
    is_active: bool = True,
    must_change_password: bool = False,
    password_hash: str = "hashed:secret",
) -> Account:
    return Account(
        id=uuid4(),
        username=username,
        username_normalized=username.casefold(),
        role=role,
        is_active=is_active,
        must_change_password=must_change_password,
        password_hash=password_hash,
    )


def _actor(*, role: str = "admin") -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=uuid4(),
        username="operator",
        role=role,
        session_id=uuid4(),
        session_token="raw-token",
    )


def test_create_user_generates_temporary_password_and_audits() -> None:
    roles = FakeRoleRepository(
        _role(code="reviewer", permission_codes=frozenset({"documents:read_all"}))
    )
    accounts = FakeAccountRepository()
    generator = FakePasswordGenerator()
    hasher = FakePasswordHasher()
    audit = FakeAuditLog()
    actor = _actor()

    result = CreateUser(
        accounts=accounts,
        roles=roles,
        permissions=FakePermissionRepository(),
        hasher=hasher,
        password_generator=generator,
        audit=audit,
    ).execute(actor, username="  Alice  ", password=None, role="reviewer")

    assert result.temporary_password == "generated-temp-password"
    assert result.user.username == "Alice"
    assert result.user.username_normalized == "alice"
    assert result.user.role == "reviewer"
    assert result.user.is_active is True
    assert result.user.must_change_password is True
    assert result.user.password_hash == "hashed:generated-temp-password"
    assert generator.calls == 1
    assert hasher.hashes == ["generated-temp-password"]
    assert accounts.created == [result.user]
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "user_created",
            "target_type": "user",
            "target_id": result.user.id,
            "details": {
                "after": {
                    "id": str(result.user.id),
                    "username": "Alice",
                    "role": "reviewer",
                    "is_active": True,
                }
            },
        }
    ]


def test_create_user_uses_explicit_temporary_password_when_provided() -> None:
    generator = FakePasswordGenerator()
    result = CreateUser(
        accounts=FakeAccountRepository(),
        roles=FakeRoleRepository(_role()),
        permissions=FakePermissionRepository(),
        hasher=FakePasswordHasher(),
        password_generator=generator,
        audit=FakeAuditLog(),
    ).execute(_actor(), username="alice", password="explicit temp password", role="reviewer")

    assert result.temporary_password == "explicit temp password"
    assert result.user.password_hash == "hashed:explicit temp password"
    assert generator.calls == 0


def test_create_administrator_requires_password_and_does_not_force_change() -> None:
    permissions = FakePermissionRepository()
    roles = FakeRoleRepository(_role(code="admin", name="Admin", permission_codes=frozenset()))
    accounts = FakeAccountRepository()
    audit = FakeAuditLog()

    def use_case() -> CreateUser:
        return CreateUser(
            accounts=accounts,
            roles=roles,
            permissions=permissions,
            hasher=FakePasswordHasher(),
            password_generator=FakePasswordGenerator(),
            audit=audit,
        )

    with pytest.raises(AdministratorPasswordRequired):
        use_case().execute(_actor(), username="root", password=None, role="admin")
    assert accounts.created == []
    assert audit.events == []

    result = use_case().execute(
        _actor(),
        username="root",
        password="administrator password 123",
        role="admin",
    )
    assert result.temporary_password is None
    assert result.user.must_change_password is False


def test_create_user_rejects_missing_or_inactive_role() -> None:
    with pytest.raises(RoleNotFound):
        CreateUser(
            accounts=FakeAccountRepository(),
            roles=FakeRoleRepository(),
            permissions=FakePermissionRepository(),
            hasher=FakePasswordHasher(),
            password_generator=FakePasswordGenerator(),
            audit=FakeAuditLog(),
        ).execute(_actor(), username="alice", password=None, role="missing")

    with pytest.raises(InactiveRole):
        CreateUser(
            accounts=FakeAccountRepository(),
            roles=FakeRoleRepository(_role(is_active=False)),
            permissions=FakePermissionRepository(),
            hasher=FakePasswordHasher(),
            password_generator=FakePasswordGenerator(),
            audit=FakeAuditLog(),
        ).execute(_actor(), username="alice", password=None, role="reviewer")


def test_create_user_rejects_role_with_permissions_actor_lacks() -> None:
    accounts = FakeAccountRepository()
    audit = FakeAuditLog()
    use_case = CreateUser(
        accounts=accounts,
        roles=FakeRoleRepository(
            _role(
                code="privileged",
                permission_codes=frozenset({"documents:read_all", "review_cases:read"}),
            )
        ),
        permissions=FakePermissionRepository({"manager": frozenset({"documents:read_all"})}),
        hasher=FakePasswordHasher(),
        password_generator=FakePasswordGenerator(),
        audit=audit,
    )

    with pytest.raises(RoleAssignmentForbidden):
        use_case.execute(
            _actor(role="manager"),
            username="alice",
            password=None,
            role="privileged",
        )
    assert accounts.created == []
    assert audit.events == []


def test_create_user_rejects_duplicate_normalized_username() -> None:
    accounts = FakeAccountRepository(_account(username="alice"))
    audit = FakeAuditLog()
    use_case = CreateUser(
        accounts=accounts,
        roles=FakeRoleRepository(_role()),
        permissions=FakePermissionRepository(),
        hasher=FakePasswordHasher(),
        password_generator=FakePasswordGenerator(),
        audit=audit,
    )

    with pytest.raises(UsernameAlreadyExists):
        use_case.execute(_actor(), username="ALICE", password=None, role="reviewer")
    assert accounts.created == []
    assert audit.events == []


def test_create_user_rejects_invalid_username() -> None:
    with pytest.raises(ValueError):
        CreateUser(
            accounts=FakeAccountRepository(),
            roles=FakeRoleRepository(_role()),
            permissions=FakePermissionRepository(),
            hasher=FakePasswordHasher(),
            password_generator=FakePasswordGenerator(),
            audit=FakeAuditLog(),
        ).execute(_actor(), username="bad name", password=None, role="reviewer")


def test_system_actor_may_grant_any_role() -> None:
    accounts = FakeAccountRepository()
    audit = FakeAuditLog()
    actor = SystemActor(name="bootstrap_admin")
    result = CreateUser(
        accounts=accounts,
        roles=FakeRoleRepository(
            _role(
                code="admin",
                name="Admin",
                permission_codes=frozenset({"documents:read_all", "roles:manage"}),
            )
        ),
        permissions=FakePermissionRepository({"none": frozenset()}),
        hasher=FakePasswordHasher(),
        password_generator=FakePasswordGenerator(),
        audit=audit,
    ).execute(actor, username="root", password="administrator password 123", role="admin")

    assert result.user.role == "admin"
    assert accounts.created == [result.user]
    assert audit.events[0]["actor"] is actor


def test_update_user_changes_username_role_and_audits() -> None:
    account = _account(username="alice", role="reviewer")
    accounts = FakeAccountRepository(account)
    roles = FakeRoleRepository(
        _role(code="admin", name="Admin", permission_codes=frozenset()),
        _role(code="reviewer", name="Reviewer", permission_codes=frozenset()),
    )
    audit = FakeAuditLog()
    sessions = FakeSessionRepository()
    actor = _actor()

    result = UpdateUser(
        accounts=accounts,
        roles=roles,
        permissions=FakePermissionRepository({"admin": ALL_PERMISSIONS}),
        sessions=sessions,
        audit=audit,
        clock=FixedClock(),
    ).execute(actor, account.id, username="Alice-Renamed", role="admin")

    assert result.username == "Alice-Renamed"
    assert result.username_normalized == "alice-renamed"
    assert result.role == "admin"
    assert accounts.saved == [result]
    assert sessions.revoked == []
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "user_updated",
            "target_type": "user",
            "target_id": account.id,
            "details": {
                "field": "username",
                "before": "alice",
                "after": "Alice-Renamed",
            },
        },
        {
            "actor": actor,
            "event_type": "user_role_changed",
            "target_type": "user",
            "target_id": account.id,
            "details": {"before": "reviewer", "after": "admin"},
        },
    ]


def test_update_user_deactivation_audits_and_revokes_sessions() -> None:
    account = _account()
    accounts = FakeAccountRepository(account)
    sessions = FakeSessionRepository()
    audit = FakeAuditLog()
    actor = _actor()

    result = UpdateUser(
        accounts=accounts,
        roles=FakeRoleRepository(),
        permissions=FakePermissionRepository(),
        sessions=sessions,
        audit=audit,
        clock=FixedClock(),
    ).execute(actor, account.id, is_active=False)

    assert result.is_active is False
    assert sessions.revoked == [(account.id, NOW)]
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "user_disabled",
            "target_type": "user",
            "target_id": account.id,
            "details": {"before": True, "after": False},
        }
    ]


def test_update_user_reactivation_requires_active_assignable_role() -> None:
    account = _account(is_active=False)
    accounts = FakeAccountRepository(account)

    def use_case(roles: FakeRoleRepository, permissions: FakePermissionRepository) -> UpdateUser:
        return UpdateUser(
            accounts=accounts,
            roles=roles,
            permissions=permissions,
            sessions=FakeSessionRepository(),
            audit=FakeAuditLog(),
            clock=FixedClock(),
        )

    with pytest.raises(InactiveRole):
        use_case(
            FakeRoleRepository(_role(is_active=False)),
            FakePermissionRepository(),
        ).execute(_actor(), account.id, is_active=True)

    with pytest.raises(RoleAssignmentForbidden):
        use_case(
            FakeRoleRepository(_role(permission_codes=frozenset({"review_cases:read"}))),
            FakePermissionRepository({"manager": frozenset({"documents:read_all"})}),
        ).execute(_actor(role="manager"), account.id, is_active=True)

    result = use_case(
        FakeRoleRepository(_role()),
        FakePermissionRepository(),
    ).execute(_actor(), account.id, is_active=True)
    assert result.is_active is True


def test_update_user_rejects_duplicate_username_excluding_self() -> None:
    alice = _account(username="alice")
    bob = _account(username="bob")
    accounts = FakeAccountRepository(alice, bob)

    use_case = UpdateUser(
        accounts=accounts,
        roles=FakeRoleRepository(),
        permissions=FakePermissionRepository(),
        sessions=FakeSessionRepository(),
        audit=FakeAuditLog(),
        clock=FixedClock(),
    )

    with pytest.raises(UsernameAlreadyExists):
        use_case.execute(_actor(), alice.id, username="BOB")
    assert accounts.saved == []


def test_update_user_enforces_last_active_administrator() -> None:
    administrator = _account(username="root", role="admin")
    accounts = FakeAccountRepository(administrator)
    roles = FakeRoleRepository(
        _role(code="admin", name="Admin", permission_codes=frozenset()),
        _role(code="reviewer", name="Reviewer", permission_codes=frozenset()),
    )
    audit = FakeAuditLog()
    use_case = UpdateUser(
        accounts=accounts,
        roles=roles,
        permissions=FakePermissionRepository({"admin": ALL_PERMISSIONS}),
        sessions=FakeSessionRepository(),
        audit=audit,
        clock=FixedClock(),
    )

    with pytest.raises(LastActiveAdministrator):
        use_case.execute(_actor(), administrator.id, role="reviewer")
    with pytest.raises(LastActiveAdministrator):
        use_case.execute(_actor(), administrator.id, is_active=False)
    assert accounts.saved == []
    assert audit.events == []
    assert accounts.admin_id_queries == [True, True]

    second_admin = _account(username="root-two", role="admin")
    accounts = FakeAccountRepository(administrator, second_admin)
    use_case = UpdateUser(
        accounts=accounts,
        roles=roles,
        permissions=FakePermissionRepository({"admin": ALL_PERMISSIONS}),
        sessions=FakeSessionRepository(),
        audit=audit,
        clock=FixedClock(),
    )
    result = use_case.execute(_actor(), administrator.id, role="reviewer")
    assert result.role == "reviewer"
    assert accounts.saved == [result]


def test_update_user_rejects_missing_user_and_invalid_username() -> None:
    account = _account()
    accounts = FakeAccountRepository(account)
    use_case = UpdateUser(
        accounts=accounts,
        roles=FakeRoleRepository(),
        permissions=FakePermissionRepository(),
        sessions=FakeSessionRepository(),
        audit=FakeAuditLog(),
        clock=FixedClock(),
    )

    with pytest.raises(UserNotFound):
        use_case.execute(_actor(), uuid4(), username="newname")
    with pytest.raises(ValueError):
        use_case.execute(_actor(), account.id, username="bad name")


def test_revoke_sessions_records_audit_and_revokes_all() -> None:
    account = _account()
    sessions = FakeSessionRepository()
    audit = FakeAuditLog()
    actor = _actor()

    result = RevokeSessions(
        accounts=FakeAccountRepository(account),
        sessions=sessions,
        audit=audit,
        clock=FixedClock(),
    ).execute(actor, account.id)

    assert result == account
    assert sessions.revoked == [(account.id, NOW)]
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "user_sessions_revoked",
            "target_type": "user",
            "target_id": account.id,
            "details": {"revoked_at": NOW.isoformat()},
        }
    ]


def test_revoke_sessions_missing_user_raises_not_found() -> None:
    with pytest.raises(UserNotFound):
        RevokeSessions(
            accounts=FakeAccountRepository(),
            sessions=FakeSessionRepository(),
            audit=FakeAuditLog(),
            clock=FixedClock(),
        ).execute(_actor(), uuid4())


def test_reset_password_hashes_forces_change_revokes_sessions_and_audits() -> None:
    account = _account(password_hash="hashed:old")
    sessions = FakeSessionRepository()
    audit = FakeAuditLog()
    actor = _actor()

    result = ResetPassword(
        accounts=FakeAccountRepository(account),
        sessions=sessions,
        hasher=FakePasswordHasher(),
        audit=audit,
        clock=FixedClock(),
    ).execute(actor, account.id, temporary_password="temporary password 123")

    assert result.password_hash == "hashed:temporary password 123"
    assert result.must_change_password is True
    assert sessions.revoked == [(account.id, NOW)]
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "user_password_reset",
            "target_type": "user",
            "target_id": account.id,
            "details": {"must_change_password": True},
        }
    ]


def test_reset_password_policy_error_before_mutation_and_missing_user() -> None:
    account = _account()
    accounts = FakeAccountRepository(account)
    sessions = FakeSessionRepository()
    audit = FakeAuditLog()
    use_case = ResetPassword(
        accounts=accounts,
        sessions=sessions,
        hasher=FakePasswordHasher(),
        audit=audit,
        clock=FixedClock(),
    )

    with pytest.raises(ValueError):
        use_case.execute(_actor(), account.id, temporary_password="")
    assert accounts.saved == []
    assert sessions.revoked == []
    assert audit.events == []

    with pytest.raises(UserNotFound):
        use_case.execute(_actor(), uuid4(), temporary_password="temporary password 123")


def test_create_role_persists_permissions_and_audits() -> None:
    roles = FakeRoleRepository()
    audit = FakeAuditLog()
    actor = _actor()

    result = CreateRole(roles=roles, audit=audit).execute(
        actor,
        code="custom_reviewer",
        name="Custom Reviewer",
        description="Reviews documents.",
        permission_codes=["review_cases:read", "documents:read_all"],
    )

    assert result.code == "custom_reviewer"
    assert result.is_system is False
    assert result.is_active is True
    assert result.permission_codes == frozenset({"documents:read_all", "review_cases:read"})
    assert roles.created == [result]
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "role_created",
            "target_type": "role",
            "target_id": uuid5(NAMESPACE_URL, "idpp:role:custom_reviewer"),
            "details": {
                "code": "custom_reviewer",
                "name": "Custom Reviewer",
                "permission_codes": ["documents:read_all", "review_cases:read"],
            },
        }
    ]


def test_create_role_rejects_duplicate_unknown_and_manage_permissions() -> None:
    existing = _role(code="custom_existing", name="Custom Existing")
    roles = FakeRoleRepository(existing)
    audit = FakeAuditLog()
    use_case = CreateRole(roles=roles, audit=audit)

    with pytest.raises(RoleConflict) as error:
        use_case.execute(
            _actor(),
            code="custom_existing",
            name="Another Name",
            description=None,
            permission_codes=[],
        )
    assert str(error.value) == "A role with this code or name already exists."

    with pytest.raises(RoleConflict) as error:
        use_case.execute(
            _actor(),
            code="another_code",
            name="Custom Existing",
            description=None,
            permission_codes=[],
        )
    assert str(error.value) == "A role with this code or name already exists."

    with pytest.raises(InvalidPermissionCodes):
        use_case.execute(
            _actor(),
            code="custom_unknown",
            name="Custom Unknown",
            description=None,
            permission_codes=["unknown:permission"],
        )

    with pytest.raises(CustomRoleCannotManageRoles):
        use_case.execute(
            _actor(),
            code="custom_manager",
            name="Custom Manager",
            description=None,
            permission_codes=["roles:manage"],
        )
    assert roles.created == []
    assert audit.events == []


def test_update_role_updates_fields_and_audits_changes() -> None:
    existing = _role(
        code="custom_editor",
        name="Custom Editor",
        description="Original description.",
        is_system=False,
        permission_codes=frozenset({"documents:read_all"}),
    )
    roles = FakeRoleRepository(existing)
    audit = FakeAuditLog()
    actor = _actor()

    result = UpdateRole(roles=roles, audit=audit).execute(
        actor,
        "custom_editor",
        name="Senior Editor",
        description="Updated description.",
        description_provided=True,
        permission_codes=["documents:read_all", "documents:correct"],
    )

    assert result.name == "Senior Editor"
    assert result.description == "Updated description."
    assert result.permission_codes == frozenset({"documents:read_all", "documents:correct"})
    assert roles.saved == [result]
    expected_changes = {
        "name": {"from": "Custom Editor", "to": "Senior Editor"},
        "description": {"from": "Original description.", "to": "Updated description."},
        "permission_codes": {
            "from": ["documents:read_all"],
            "to": ["documents:correct", "documents:read_all"],
        },
    }
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "role_updated",
            "target_type": "role",
            "target_id": uuid5(NAMESPACE_URL, "idpp:role:custom_editor"),
            "details": {"code": "custom_editor", "changes": expected_changes},
        }
    ]


def test_update_role_no_changes_skips_save_and_audit() -> None:
    existing = _role(
        code="custom_editor",
        name="Custom Editor",
        description="Original description.",
        is_system=False,
        permission_codes=frozenset({"documents:read_all"}),
    )
    roles = FakeRoleRepository(existing)
    audit = FakeAuditLog()

    result = UpdateRole(roles=roles, audit=audit).execute(
        _actor(),
        "custom_editor",
        name="Custom Editor",
        description="Original description.",
        description_provided=True,
        permission_codes=["documents:read_all"],
        is_active=True,
    )

    assert result.name == "Custom Editor"
    assert roles.saved == []
    assert audit.events == []


def test_update_role_rejects_name_conflict() -> None:
    role_one = _role(code="role_one", name="Role One", is_system=False)
    role_two = _role(code="role_two", name="Role Two", is_system=False)
    roles = FakeRoleRepository(role_one, role_two)
    audit = FakeAuditLog()

    with pytest.raises(RoleConflict) as error:
        UpdateRole(roles=roles, audit=audit).execute(
            _actor(),
            "role_one",
            name="Role Two",
        )

    assert str(error.value) == "A role with this name already exists."
    assert roles.saved == []
    assert audit.events == []


def test_update_role_enforces_catalog_and_roles_manage_protections() -> None:
    custom = _role(code="custom_role", name="Custom Role", is_system=False)
    admin = _role(
        code="admin",
        name="Admin",
        is_system=True,
        permission_codes=frozenset({"roles:manage"}),
    )
    roles = FakeRoleRepository(custom, admin)
    audit = FakeAuditLog()
    use_case = UpdateRole(roles=roles, audit=audit)

    with pytest.raises(InvalidPermissionCodes):
        use_case.execute(_actor(), "custom_role", permission_codes=["unknown:permission"])
    with pytest.raises(OnlyAdminMayManageRoles):
        use_case.execute(_actor(), "custom_role", permission_codes=["roles:manage"])
    with pytest.raises(AdminRoleMustRetainRolesManage):
        use_case.execute(_actor(), "admin", permission_codes=["documents:read_all"])
    assert roles.saved == []
    assert audit.events == []


def test_update_role_enforces_deactivation_rules_and_audits_activation_events() -> None:
    admin = _role(code="admin", name="Admin", is_system=True)
    assigned = _role(code="assigned_role", name="Assigned Role", is_system=False)
    idle = _role(code="idle_role", name="Idle Role", is_system=False)
    roles = FakeRoleRepository(admin, assigned, idle, active_assignments={"assigned_role"})
    audit = FakeAuditLog()
    use_case = UpdateRole(roles=roles, audit=audit)

    with pytest.raises(AdminRoleCannotBeDeactivated):
        use_case.execute(_actor(), "admin", is_active=False)
    with pytest.raises(RoleHasActiveAssignments):
        use_case.execute(_actor(), "assigned_role", is_active=False)

    deactivated = use_case.execute(_actor(), "idle_role", is_active=False)
    assert deactivated.is_active is False
    activated = use_case.execute(_actor(), "idle_role", is_active=True)
    assert activated.is_active is True
    assert [event["event_type"] for event in audit.events] == [
        "role_deactivated",
        "role_activated",
    ]


def test_update_role_missing_role_and_description_null_handling() -> None:
    existing = _role(
        code="custom_role",
        name="Custom Role",
        description="Original",
        is_system=False,
    )
    roles = FakeRoleRepository(existing)
    audit = FakeAuditLog()
    use_case = UpdateRole(roles=roles, audit=audit)

    with pytest.raises(RoleNotFound):
        use_case.execute(_actor(), "missing", name="Name")

    omitted = use_case.execute(
        _actor(), "custom_role", description=None, description_provided=False
    )
    assert omitted.description == "Original"
    assert roles.saved == []

    cleared = use_case.execute(_actor(), "custom_role", description=None, description_provided=True)
    assert cleared.description is None
    assert audit.events[0]["details"] == {
        "code": "custom_role",
        "changes": {"description": {"from": "Original", "to": None}},
    }


def test_account_and_role_use_cases_import_without_framework_or_persistence() -> None:
    script = (
        "import sys\n"
        "import idpp.application.use_cases.accounts\n"
        "import idpp.application.use_cases.roles\n"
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
