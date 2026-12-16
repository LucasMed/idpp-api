import type { User } from '../../types'
import type { RolesGateway } from './roles'

export interface CreateUserPayload {
  username: string
  role: string
  password?: string
}

export type UpdateUserPayload = Partial<Pick<User, 'username' | 'role' | 'is_active'>>

export type CreatedUserResponse = User & { temporary_password?: string }

export interface UsersGateway {
  list(): Promise<User[]>
  create(payload: CreateUserPayload): Promise<CreatedUserResponse>
  update(userId: string, changes: UpdateUserPayload): Promise<User>
  revokeSessions(userId: string): Promise<User>
  resetPassword(userId: string, temporaryPassword: string): Promise<User>
}

export interface UsersPagePorts {
  users: UsersGateway
  roles: RolesGateway
}
