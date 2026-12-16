import { useEffect, useMemo, useState } from 'react'
import type { UpdateUserPayload, UsersPagePorts } from '../../application/ports/users'
import {
  createUser as createUserUseCase,
  loadUsersPage,
  resetUserPassword,
  revokeUserSessions,
  updateUser as updateUserUseCase,
} from '../../application/useCases/users'
import {
  assignableRoles as getAssignableRoles,
  resolveAssignableRole,
  temporaryPasswordError,
  userAdminCapabilities,
  type UserAdminCapabilities,
} from '../../domain/users'
import type { RoleDefinition, User, UserRole } from '../../types'
import { errorMessage } from '../../utils'

type CreatedTemporaryPassword = { username: string; password: string }

export interface UseUsersPageResult extends UserAdminCapabilities {
  users: User[]
  roles: RoleDefinition[]
  assignableRoles: RoleDefinition[]
  draftNames: Record<string, string>
  username: string
  password: string
  role: UserRole
  createdTemporaryPassword: CreatedTemporaryPassword | null
  error: string
  notice: string
  loading: boolean
  saving: boolean
  temporaryPasswords: Record<string, string>
  setUsername: (value: string) => void
  setPassword: (value: string) => void
  setRole: (role: UserRole) => void
  setDraftName: (userId: string, value: string) => void
  setTemporaryPassword: (userId: string, value: string) => void
  createUser: () => Promise<void>
  copyTemporaryPassword: () => Promise<void>
  updateUser: (userId: string, changes: UpdateUserPayload) => Promise<void>
  revokeSessions: (userId: string) => Promise<void>
  resetPassword: (userId: string) => Promise<void>
}

export function useUsersPage(
  ports: UsersPagePorts,
  options: { permissions: string[] },
): UseUsersPageResult {
  const { permissions } = options
  const permissionsKey = permissions.join('\u0000')
  const stablePermissions = useMemo(
    () => (permissionsKey === '' ? [] : permissionsKey.split('\u0000')),
    [permissionsKey],
  )
  const [users, setUsers] = useState<User[]>([])
  const [roles, setRoles] = useState<RoleDefinition[]>([])
  const [draftNames, setDraftNames] = useState<Record<string, string>>({})
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [createdTemporaryPassword, setCreatedTemporaryPassword] =
    useState<CreatedTemporaryPassword | null>(null)
  const [role, setRoleState] = useState<UserRole>('reviewer')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [temporaryPasswords, setTemporaryPasswords] = useState<Record<string, string>>({})

  const capabilities = useMemo(
    () => userAdminCapabilities({ permissions: stablePermissions }),
    [stablePermissions],
  )
  const usersGateway = ports.users
  const rolesGateway = ports.roles

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await loadUsersPage(
          { users: usersGateway, roles: rolesGateway },
          stablePermissions,
        )
        if (!active) return
        setUsers(data.users)
        setRoles(data.roles)
        setRoleState((current) => resolveAssignableRole(data.roles, current, stablePermissions))
      } catch (loadError) {
        if (active) setError(errorMessage(loadError))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [rolesGateway, stablePermissions, usersGateway])

  const assignableRoleOptions = useMemo(
    () => getAssignableRoles(roles, stablePermissions),
    [roles, stablePermissions],
  )

  async function reloadUsers(): Promise<void> {
    const data = await loadUsersPage(
      { users: usersGateway, roles: rolesGateway },
      stablePermissions,
    )
    setUsers(data.users)
    setRoles(data.roles)
  }

  function setRole(nextRole: UserRole): void {
    setRoleState(nextRole)
    if (nextRole !== 'admin') setPassword('')
  }

  function setDraftName(userId: string, value: string): void {
    setDraftNames((current) => ({ ...current, [userId]: value }))
  }

  function setTemporaryPassword(userId: string, value: string): void {
    setTemporaryPasswords((current) => ({ ...current, [userId]: value }))
  }

  async function createUser(): Promise<void> {
    setError('')
    setNotice('')
    setCreatedTemporaryPassword(null)
    setSaving(true)
    try {
      const created = await createUserUseCase(usersGateway, { username, password, role })
      setUsername('')
      setPassword('')
      if (created.temporary_password) {
        setCreatedTemporaryPassword({
          username: created.username,
          password: created.temporary_password,
        })
        setNotice('Account created. Copy the temporary password before sharing it.')
      } else {
        setNotice('Account created.')
      }
      await reloadUsers()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function copyTemporaryPassword(): Promise<void> {
    if (!createdTemporaryPassword) return
    setError('')
    try {
      await navigator.clipboard.writeText(createdTemporaryPassword.password)
      setNotice(`Temporary password copied for ${createdTemporaryPassword.username}.`)
    } catch (copyError) {
      setError(errorMessage(copyError))
    }
  }

  async function updateUser(userId: string, changes: UpdateUserPayload): Promise<void> {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      await updateUserUseCase(usersGateway, userId, changes)
      setNotice('Account updated.')
      await reloadUsers()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function revokeSessions(userId: string): Promise<void> {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      await revokeUserSessions(usersGateway, userId)
      setNotice('Active sessions revoked.')
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  async function resetPassword(userId: string): Promise<void> {
    const temporaryPassword = temporaryPasswords[userId]?.trim() ?? ''
    const validationError = temporaryPasswordError(temporaryPassword)
    if (validationError) {
      setError(validationError)
      return
    }
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await resetUserPassword(usersGateway, userId, temporaryPassword)
      setTemporaryPasswords((current) => ({ ...current, [userId]: '' }))
      setNotice(`Temporary password set for ${updated.username}.`)
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  return {
    ...capabilities,
    users,
    roles,
    assignableRoles: assignableRoleOptions,
    draftNames,
    username,
    password,
    role,
    createdTemporaryPassword,
    error,
    notice,
    loading,
    saving,
    temporaryPasswords,
    setUsername,
    setPassword,
    setRole,
    setDraftName,
    setTemporaryPassword,
    createUser,
    copyTemporaryPassword,
    updateUser,
    revokeSessions,
    resetPassword,
  }
}
