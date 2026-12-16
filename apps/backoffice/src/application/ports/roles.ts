import type { RoleUpdateChanges } from '../../domain/roles'
import type { PermissionDefinition, RoleDefinition } from '../../types'

export interface CreateRolePayload {
  code: string
  name: string
  description: string | null
  permission_codes: string[]
}

export type UpdateRolePayload = RoleUpdateChanges

export interface RolesGateway {
  listPermissions(): Promise<PermissionDefinition[]>
  list(): Promise<RoleDefinition[]>
  create(payload: CreateRolePayload): Promise<RoleDefinition>
  update(code: string, changes: UpdateRolePayload): Promise<RoleDefinition>
}

export interface RolesPagePorts {
  roles: RolesGateway
}
