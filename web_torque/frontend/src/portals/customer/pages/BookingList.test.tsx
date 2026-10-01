import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/utils'
import BookingList from './BookingList'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async (orig) => ({
  ...(await orig<typeof import('react-router-dom')>()),
  useNavigate: () => navigateMock,
}))
vi.mock('@/services/bookings', () => ({
  getBookings: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, limit: 10, pages: 0 }),
}))

describe('BookingList empty-state CTA', () => {
  it('double-click on Book a Service pushes a single history entry', async () => {
    renderWithProviders(<BookingList />)
    await userEvent.dblClick(await screen.findByRole('button', { name: /book a service/i }))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith('/customer/search')
  })
})
