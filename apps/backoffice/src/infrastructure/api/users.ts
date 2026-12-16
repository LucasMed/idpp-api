import type { User } from '../../types'
import { httpClient } from '../http/client'

export interface CreateUserPayload {
  username: string
  role: string
  password?: string
}

export type UpdateUserPayload = Partial<Pick<User, 'username' | 'role' | 'is_active'>>

export type CreatedUserResponse = User & { temporary_password?: string }

export const usersApi = {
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
