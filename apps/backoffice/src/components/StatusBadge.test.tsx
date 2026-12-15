import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import StatusBadge from './StatusBadge'

describe('StatusBadge', () => {
  it('renders a humanized status label', () => {
    render(<StatusBadge status="needs_review" />)

    expect(screen.getByText('needs review')).toBeInTheDocument()
  })
})
