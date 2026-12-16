import { describe, expect, it, vi } from 'vitest'
import type { RoleDefinition, User } from '../../types'
import type { RolesGateway } from '../ports/roles'
import type { UsersGateway } from '../ports/users'
import {
  createUser,
  loadUsersPage,
  resetUserPassword,
  revokeUserSessions,
  updateUser,
} from './users'

const user: User = {
  id: 'user-1',
  username: 'alice',
  role: 'reviewer',
  is_active: true,
  must_change_password: false,
}

const role: RoleDefinition = {
  code: 'reviewer',
  name: 'Reviewer',
  description: null,
  is_system: true,
  is_active: true,
  permission_codes: [],
}

function createUsersGateway(overrides: Partial<UsersGateway> = {}): UsersGateway {
  return {
    list: vi.fn().mockResolvedValue([user]),
    create: vi.fn().mockResolvedValue({ ...user, temporary_password: 'temporary-password' }),
    update: vi.fn().mockResolvedValue(user),
    revokeSessions: vi.fn().mockResolvedValue(user),
    resetPassword: vi.fn().mockResolvedValue(user),
    ...overrides,
  }
}

function createRolesGateway(overrides: Partial<RolesGateway> = {}): RolesGateway {
  return {
    list: vi.fn().mockResolvedValue([role]),
    listPermissions: vi.fn().mockResolvedValue([]),
    create: vi.fn().mockResolvedValue(role),
    update: vi.fn().mockResolvedValue(role),
    ...overrides,
  }
}

describe('user administration use cases', () => {
  it('loads users and roles according to permissions', async () => {
    const users = createUsersGateway()
    const roles = createRolesGateway()

    const readable = await loadUsersPage(
      { users, roles },
      ['users:read', 'roles:manage'],
    )
    expect(users.list).toHaveBeenCalledTimes(1)
    expect(roles.list).toHaveBeenCalledTimes(1)
    expect(readable).toEqual({ users: [user], roles: [role] })

    const forbidden = await loadUsersPage({ users, roles }, [])
    expect(users.list).toHaveBeenCalledTimes(1)
    expect(roles.list).toHaveBeenCalledTimes(1)
    expect(forbidden).toEqual({ users: [], roles: [] })
  })

  it('builds the create payload by role', async () => {
    const users = createUsersGateway()

    await createUser(users, { username: 'root', password: 'secret', role: 'admin' })
    expect(users.create).toHaveBeenCalledWith({
      username: 'root',
      password: 'secret',
      role: 'admin',
    })

    await createUser(users, { username: 'bob', password: 'ignored', role: 'reviewer' })
    expect(users.create).toHaveBeenLastCalledWith({ username: 'bob', role: 'reviewer' })
  })

  it('delegates updates, session revocation, and password resets', async () => {
    const users = createUsersGateway()

    await updateUser(users, 'user-1', { username: 'alice-renamed' })
    await revokeUserSessions(users, 'user-1')
    await resetUserPassword(users, 'user-1', 'temporary password 123')

    expect(users.update).toHaveBeenCalledWith('user-1', { username: 'alice-renamed' })
    expect(users.revokeSessions).toHaveBeenCalledWith('user-1')
    expect(users.resetPassword).toHaveBeenCalledWith('user-1', 'temporary password 123')
  })
})
