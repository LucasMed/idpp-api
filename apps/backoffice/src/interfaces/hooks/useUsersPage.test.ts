import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { UsersPagePorts } from '../../application/ports/users'
import { Permission } from '../../domain/permissions'
import type { RoleDefinition } from '../../types'
import { useUsersPage } from './useUsersPage'

const roles: RoleDefinition[] = [
  {
    code: 'admin',
    name: 'Admin',
    description: null,
    is_system: true,
    is_active: true,
    permission_codes: [],
  },
  {
    code: 'reviewer',
    name: 'Reviewer',
    description: null,
    is_system: true,
    is_active: true,
    permission_codes: [],
  },
]

describe('useUsersPage', () => {
  it('loads users and roles and handles the temporary password creation flow', async () => {
    const usersList = vi.fn().mockResolvedValue([])
    const usersCreate = vi.fn().mockResolvedValue({
      id: 'user-2',
      username: 'bob',
      role: 'reviewer',
      is_active: true,
      must_change_password: true,
      temporary_password: 'temporary-password',
    })
    const ports = {
      users: {
        list: usersList,
        create: usersCreate,
        update: vi.fn(),
        revokeSessions: vi.fn(),
        resetPassword: vi.fn(),
      },
      roles: {
        list: vi.fn().mockResolvedValue(roles),
        listPermissions: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
      },
    } as unknown as UsersPagePorts

    const { result } = renderHook(() =>
      useUsersPage(ports, {
        permissions: [Permission.usersRead, Permission.usersManage, Permission.rolesManage],
      }),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(usersList).toHaveBeenCalledTimes(1)
    expect(result.current.assignableRoles.map((item) => item.code)).toEqual(['admin', 'reviewer'])
    expect(result.current.role).toBe('reviewer')
    expect(result.current.canCreateAccounts).toBe(true)

    act(() => {
      result.current.setPassword('temporary')
      result.current.setRole('reviewer')
    })
    expect(result.current.password).toBe('')

    act(() => {
      result.current.setUsername('bob')
    })
    await act(async () => {
      await result.current.createUser()
    })

    expect(usersCreate).toHaveBeenCalledWith({ username: 'bob', role: 'reviewer' })
    expect(result.current.createdTemporaryPassword).toEqual({
      username: 'bob',
      password: 'temporary-password',
    })
    expect(result.current.notice).toBe(
      'Account created. Copy the temporary password before sharing it.',
    )
    expect(usersList).toHaveBeenCalledTimes(2)
  })

  it('validates temporary passwords before resetting them', async () => {
    const resetPassword = vi.fn().mockResolvedValue({
      id: 'user-1',
      username: 'alice',
      role: 'reviewer',
      is_active: true,
      must_change_password: true,
    })
    const ports = {
      users: {
        list: vi.fn().mockResolvedValue([]),
        create: vi.fn(),
        update: vi.fn(),
        revokeSessions: vi.fn(),
        resetPassword,
      },
      roles: {
        list: vi.fn().mockResolvedValue([]),
        listPermissions: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
      },
    } as unknown as UsersPagePorts

    const { result } = renderHook(() =>
      useUsersPage(ports, { permissions: [Permission.usersRead, Permission.usersManage] }),
    )
    await waitFor(() => expect(result.current.loading).toBe(false))

    await act(async () => {
      await result.current.resetPassword('user-1')
    })
    expect(result.current.error).toBe(
      'Temporary passwords must contain at least 12 characters.',
    )
    expect(resetPassword).not.toHaveBeenCalled()

    act(() => {
      result.current.setTemporaryPassword('user-1', 'temporary password 123')
    })
    await act(async () => {
      await result.current.resetPassword('user-1')
    })
    expect(resetPassword).toHaveBeenCalledWith('user-1', 'temporary password 123')
  })
})
