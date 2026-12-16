import type {
  CreateRolePayload,
  RolesGateway,
  UpdateRolePayload,
} from '../../application/ports/roles'
import type { PermissionDefinition, RoleDefinition } from '../../types'
import { httpClient } from '../http/client'

export const rolesApi: RolesGateway = {
  listPermissions(): Promise<PermissionDefinition[]> {
    return httpClient.get<PermissionDefinition[]>('/admin/permissions')
  },

  list(): Promise<RoleDefinition[]> {
    return httpClient.get<RoleDefinition[]>('/admin/roles')
  },

  create(payload: CreateRolePayload): Promise<RoleDefinition> {
    return httpClient.post<RoleDefinition>('/admin/roles', payload)
  },

  update(code: string, changes: UpdateRolePayload): Promise<RoleDefinition> {
    return httpClient.patch<RoleDefinition>(
      `/admin/roles/${encodeURIComponent(code)}`,
      changes,
    )
  },
}
