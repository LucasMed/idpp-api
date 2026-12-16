import { userAdminCapabilities } from '../../domain/users'
import type { RoleDefinition, User } from '../../types'
import type {
  CreateUserPayload,
  CreatedUserResponse,
  UpdateUserPayload,
  UsersGateway,
  UsersPagePorts,
} from '../ports/users'

export interface UsersPageData {
  users: User[]
  roles: RoleDefinition[]
}

export async function loadUsersPage(
  gateways: UsersPagePorts,
  permissions: string[],
): Promise<UsersPageData> {
  const capabilities = userAdminCapabilities({ permissions })
  const [users, roles] = await Promise.all([
    capabilities.canReadUsers ? gateways.users.list() : Promise.resolve([]),
    capabilities.canManageRoles ? gateways.roles.list() : Promise.resolve([]),
  ])
  return { users, roles }
}

export interface CreateUserInput {
  username: string
  password: string
  role: string
}

export async function createUser(
  port: UsersGateway,
  input: CreateUserInput,
): Promise<CreatedUserResponse> {
  const payload: CreateUserPayload =
    input.role === 'admin'
      ? { username: input.username, password: input.password, role: input.role }
      : { username: input.username, role: input.role }
  return port.create(payload)
}

export async function updateUser(
  port: UsersGateway,
  userId: string,
  changes: UpdateUserPayload,
): Promise<User> {
  return port.update(userId, changes)
}

export async function revokeUserSessions(port: UsersGateway, userId: string): Promise<User> {
  return port.revokeSessions(userId)
}

export async function resetUserPassword(
  port: UsersGateway,
  userId: string,
  temporaryPassword: string,
): Promise<User> {
  return port.resetPassword(userId, temporaryPassword)
}
