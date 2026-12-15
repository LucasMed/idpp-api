import { describe, expect, it } from 'vitest'
import type { AuthenticatedUser } from '../types'
import { isRouteAllowed, navigate, routeFromHash } from './router'

function userWith(permissions: string[]): AuthenticatedUser {
  return {
    id: 'user-1',
    username: 'operator',
    role: 'custom',
    is_active: true,
    must_change_password: false,
    permissions,
  }
}

describe('router', () => {
  it('parses known, detail, and unknown hashes with dashboard fallback', () => {
    window.location.hash = '#/queue'
    expect(routeFromHash()).toBe('queue')

    window.location.hash = '#/case/abc'
    expect(routeFromHash()).toBe('case/abc')

    window.location.hash = '#/run/123'
    expect(routeFromHash()).toBe('run/123')

    window.location.hash = '#/unknown'
    expect(routeFromHash()).toBe('dashboard')
  })

  it('navigates by updating the hash', () => {
    navigate('roles')
    expect(window.location.hash).toBe('#/roles')
  })

  it('guards routes using the permission list', () => {
    const user = userWith(['review_cases:read', 'processing_runs:read'])

    expect(isRouteAllowed(user, 'dashboard')).toBe(true)
    expect(isRouteAllowed(user, 'queue')).toBe(true)
    expect(isRouteAllowed(user, 'case/abc')).toBe(true)
    expect(isRouteAllowed(user, 'run/abc')).toBe(true)
    expect(isRouteAllowed(user, 'documents')).toBe(false)
    expect(isRouteAllowed(user, 'roles')).toBe(false)
    expect(isRouteAllowed(user, 'audit')).toBe(false)
    expect(isRouteAllowed(userWith([]), 'queue')).toBe(false)
    expect(isRouteAllowed(userWith([]), 'case/abc')).toBe(false)
  })
})
