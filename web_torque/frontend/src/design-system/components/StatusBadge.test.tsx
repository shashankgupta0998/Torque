import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { StatusBadge } from './StatusBadge'

describe('StatusBadge', () => {
  it('shows the human label for a known booking status', () => {
    render(<StatusBadge status="awaiting_approval" />)
    expect(screen.getByText('Awaiting Approval')).toBeInTheDocument()
  })

  it('falls back to the raw value for an unknown status', () => {
    render(<StatusBadge status="on_hold" />)
    expect(screen.getByText('on_hold')).toHaveClass('text-content-muted')
  })
})
