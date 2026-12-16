import { describe, expect, it } from 'vitest'
import { can, canAccessNavigation, canAccessRoute, hasPermission, Permission } from './permissions'

function subject(permissions: string[]) {
  return { permissions }
}

describe('permission policy', () => {
  it('checks permission codes', () => {
    const user = subject([Permission.reviewCasesRead])

    expect(hasPermission(user, Permission.reviewCasesRead)).toBe(true)
    expect(hasPermission(user, Permission.usersRead)).toBe(false)
    expect(can(user, Permission.reviewCasesRead)).toBe(true)
  })

  it('guards routes from the user permissions', () => {
    const user = subject([Permission.reviewCasesRead, Permission.processingRunsRead])

    expect(canAccessRoute(user, 'dashboard')).toBe(true)
    expect(canAccessRoute(user, 'queue')).toBe(true)
    expect(canAccessRoute(user, 'case/abc')).toBe(true)
    expect(canAccessRoute(user, 'run/abc')).toBe(true)
    expect(canAccessRoute(user, 'documents')).toBe(false)
    expect(canAccessRoute(user, 'roles')).toBe(false)
    expect(canAccessRoute(user, 'audit')).toBe(false)
    expect(canAccessRoute(user, 'unknown')).toBe(false)
    expect(canAccessRoute(subject([]), 'case/abc')).toBe(false)
    expect(canAccessRoute(subject([]), 'dashboard')).toBe(true)
  })

  it('guards navigation items from the user permissions', () => {
    const user = subject([Permission.documentsUpload, Permission.usersRead])

    expect(canAccessNavigation(user, 'dashboard')).toBe(true)
    expect(canAccessNavigation(user, 'upload')).toBe(true)
    expect(canAccessNavigation(user, 'users')).toBe(true)
    expect(canAccessNavigation(user, 'queue')).toBe(false)
    expect(canAccessNavigation(user, 'documents')).toBe(false)
    expect(canAccessNavigation(user, 'roles')).toBe(false)
    expect(canAccessNavigation(user, 'audit')).toBe(false)
  })
})
