import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/utils'
import BookingList from './BookingList'
import { getBookings } from '@/services/bookings'

vi.mock('@/services/bookings', () => ({ getBookings: vi.fn() }))

describe('BookingList failure handling', () => {
  beforeEach(() => {
    vi.mocked(getBookings).mockReset()
  })

  it('shows an error with Retry, not empty copy, when the request fails', async () => {
    vi.mocked(getBookings).mockRejectedValue(new Error('405'))

    renderWithProviders(<BookingList />)

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    expect(screen.queryByText('No active bookings')).not.toBeInTheDocument()
  })

  it('shows the error state on the Past tab too', async () => {
    vi.mocked(getBookings).mockRejectedValue(new Error('405'))

    renderWithProviders(<BookingList />)
    await userEvent.click(screen.getByRole('tab', { name: 'Past' }))

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText('No past bookings')).not.toBeInTheDocument()
  })

  it('shows empty copy after a successful empty response', async () => {
    vi.mocked(getBookings).mockResolvedValue({ items: [], total: 0, page: 1, limit: 10, pages: 0 })

    renderWithProviders(<BookingList />)

    expect(await screen.findByText('No active bookings')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
