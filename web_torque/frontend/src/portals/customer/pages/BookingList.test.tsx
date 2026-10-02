import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/utils'
import BookingList from './BookingList'
import { getBookings } from '@/services/bookings'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async (orig) => ({
  ...(await orig<typeof import('react-router-dom')>()),
  useNavigate: () => navigateMock,
}))
vi.mock('@/services/bookings', () => ({ getBookings: vi.fn() }))

describe('BookingList empty-state CTA', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    vi.mocked(getBookings).mockReset()
    vi.mocked(getBookings).mockResolvedValue({ items: [], total: 0, page: 1, limit: 10, pages: 0 })
  })

  it('double-click on Book a Service pushes a single history entry', async () => {
    renderWithProviders(<BookingList />)
    await userEvent.dblClick(await screen.findByRole('button', { name: /book a service/i }))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith('/customer/search')
  })
})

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
