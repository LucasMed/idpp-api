import type {
  CreateUserPayload,
  CreatedUserResponse,
  UpdateUserPayload,
  UsersGateway,
} from '../../application/ports/users'
import type { User } from '../../types'
import { httpClient } from '../http/client'

export const usersApi: UsersGateway = {
  list(): Promise<User[]> {
    return httpClient.get<User[]>('/admin/users')
  },

  create(payload: CreateUserPayload): Promise<CreatedUserResponse> {
    return httpClient.post<CreatedUserResponse>('/admin/users', payload)
  },

  update(userId: string, changes: UpdateUserPayload): Promise<User> {
    return httpClient.patch<User>(`/admin/users/${userId}`, changes)
  },

  revokeSessions(userId: string): Promise<User> {
    return httpClient.post<User>(`/admin/users/${userId}/revoke-sessions`)
  },

  resetPassword(userId: string, temporaryPassword: string): Promise<User> {
    return httpClient.post<User>(`/admin/users/${userId}/reset-password`, {
      temporary_password: temporaryPassword,
    })
  },
}
