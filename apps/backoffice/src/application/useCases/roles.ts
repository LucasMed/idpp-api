import { sortedPermissionCodes } from '../../domain/roles'
import type { PermissionDefinition, RoleDefinition } from '../../types'
import type {
  CreateRolePayload,
  RolesGateway,
  UpdateRolePayload,
} from '../ports/roles'

export interface RolesPageData {
  roles: RoleDefinition[]
  permissions: PermissionDefinition[]
}

export async function loadRoles(port: RolesGateway): Promise<RolesPageData> {
  const [roles, permissions] = await Promise.all([port.list(), port.listPermissions()])
  return { roles, permissions }
}

export interface CreateRoleInput {
  code: string
  name: string
  description: string
  selectedPermissions: ReadonlySet<string>
}

export async function createRole(
  port: RolesGateway,
  input: CreateRoleInput,
): Promise<RoleDefinition> {
  const payload: CreateRolePayload = {
    code: input.code.trim(),
    name: input.name.trim(),
    description: input.description.trim() || null,
    permission_codes: sortedPermissionCodes(input.selectedPermissions),
  }
  return port.create(payload)
}

export async function updateRole(
  port: RolesGateway,
  code: string,
  changes: UpdateRolePayload,
): Promise<RoleDefinition> {
  return port.update(code, changes)
}
