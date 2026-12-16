import { describe, expect, it, vi } from 'vitest'
import type { PermissionDefinition, RoleDefinition } from '../../types'
import type { RolesGateway } from '../ports/roles'
import { createRole, loadRoles, updateRole } from './roles'

const role: RoleDefinition = {
  code: 'custom_editor',
  name: 'Custom Editor',
  description: 'Original.',
  is_system: false,
  is_active: true,
  permission_codes: ['documents:read_all'],
}

const permission: PermissionDefinition = {
  code: 'users:read',
  name: 'Read users',
  description: 'View user accounts.',
}

function createRolesGateway(overrides: Partial<RolesGateway> = {}): RolesGateway {
  return {
    list: vi.fn().mockResolvedValue([role]),
    listPermissions: vi.fn().mockResolvedValue([permission]),
    create: vi.fn().mockResolvedValue(role),
    update: vi.fn().mockResolvedValue(role),
    ...overrides,
  }
}

describe('role administration use cases', () => {
  it('loads roles and the permission catalog', async () => {
    const roles = createRolesGateway()

    const data = await loadRoles(roles)

    expect(roles.list).toHaveBeenCalledTimes(1)
    expect(roles.listPermissions).toHaveBeenCalledTimes(1)
    expect(data).toEqual({ roles: [role], permissions: [permission] })
  })

  it('normalizes create role input', async () => {
    const roles = createRolesGateway()

    await createRole(roles, {
      code: ' custom_role ',
      name: ' Custom Role ',
      description: '  Description.  ',
      selectedPermissions: new Set(['users:read', 'documents:upload']),
    })
    expect(roles.create).toHaveBeenCalledWith({
      code: 'custom_role',
      name: 'Custom Role',
      description: 'Description.',
      permission_codes: ['documents:upload', 'users:read'],
    })

    await createRole(roles, {
      code: 'custom_role',
      name: 'Custom Role',
      description: '   ',
      selectedPermissions: new Set(),
    })
    expect(roles.create).toHaveBeenLastCalledWith({
      code: 'custom_role',
      name: 'Custom Role',
      description: null,
      permission_codes: [],
    })
  })

  it('delegates role updates', async () => {
    const roles = createRolesGateway()

    await updateRole(roles, 'custom_editor', { is_active: false })

    expect(roles.update).toHaveBeenCalledWith('custom_editor', { is_active: false })
  })
})
