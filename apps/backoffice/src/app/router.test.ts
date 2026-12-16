import { describe, expect, it } from 'vitest'
import { navigate, routeFromHash } from './router'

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
})
