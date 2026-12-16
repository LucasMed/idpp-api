import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { RolesPagePorts } from '../../application/ports/roles'
import type { PermissionDefinition, RoleDefinition } from '../../types'
import { useRolesPage } from './useRolesPage'

const customRole: RoleDefinition = {
  code: 'custom_editor',
  name: 'Custom Editor',
  description: 'Original.',
  is_system: false,
  is_active: true,
  permission_codes: ['documents:read_all'],
}

const adminRole: RoleDefinition = {
  code: 'admin',
  name: 'Admin',
  description: null,
  is_system: true,
  is_active: true,
  permission_codes: ['roles:manage'],
}

const permissions: PermissionDefinition[] = [
  { code: 'roles:manage', name: 'Manage roles', description: 'Manage roles.' },
  { code: 'users:read', name: 'Read users', description: 'Read users.' },
  { code: 'documents:read_all', name: 'Read documents', description: 'Read documents.' },
]

describe('useRolesPage', () => {
  it('loads roles and filters the protected permission from the picker catalog', async () => {
    const ports = {
      roles: {
        list: vi.fn().mockResolvedValue([customRole, adminRole]),
        listPermissions: vi.fn().mockResolvedValue(permissions),
        create: vi.fn(),
        update: vi.fn(),
      },
    } as unknown as RolesPagePorts

    const { result } = renderHook(() => useRolesPage(ports))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.roles).toHaveLength(2)
    expect(result.current.assignablePermissions.map((item) => item.code)).toEqual([
      'users:read',
      'documents:read_all',
    ])
    expect(result.current.canCreateRole).toBe(false)
  })

  it('creates roles and saves edited role changes through the gateway', async () => {
    const list = vi.fn().mockResolvedValue([customRole, adminRole])
    const create = vi.fn().mockResolvedValue({
      ...customRole,
      code: 'custom_role',
      name: 'Custom Role',
    })
    const update = vi.fn().mockResolvedValue({
      ...customRole,
      name: 'Senior Editor',
    })
    const ports = {
      roles: {
        list,
        listPermissions: vi.fn().mockResolvedValue(permissions),
        create,
        update,
      },
    } as unknown as RolesPagePorts

    const { result } = renderHook(() => useRolesPage(ports))
    await waitFor(() => expect(result.current.loading).toBe(false))

    act(() => {
      result.current.setCode(' custom_role ')
      result.current.setName(' Custom Role ')
      result.current.setDescription(' Description. ')
      result.current.setSelected(new Set(['users:read', 'documents:read_all']))
    })
    expect(result.current.canCreateRole).toBe(true)
    await act(async () => {
      await result.current.createRole()
    })
    expect(create).toHaveBeenCalledWith({
      code: 'custom_role',
      name: 'Custom Role',
      description: 'Description.',
      permission_codes: ['documents:read_all', 'users:read'],
    })
    expect(result.current.notice).toBe('Role Custom Role created.')

    act(() => {
      result.current.startEditing(customRole)
      result.current.setEditName(' Senior Editor ')
      result.current.setEditPermissions(new Set(['documents:read_all', 'users:read']))
    })
    await act(async () => {
      await result.current.saveRole(customRole)
    })
    expect(update).toHaveBeenCalledWith('custom_editor', {
      name: 'Senior Editor',
      permission_codes: ['documents:read_all', 'users:read'],
    })
    expect(result.current.editingCode).toBeNull()
  })
})
