import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/utils'
import Dashboard from './Dashboard'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async (orig) => ({
  ...(await orig<typeof import('react-router-dom')>()),
  useNavigate: () => navigateMock,
}))
vi.mock('@/services/bookings', () => ({
  getBookings: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, limit: 5, pages: 0 }),
}))
vi.mock('@/services/customers', () => ({ getVehicles: vi.fn().mockResolvedValue([]) }))
vi.mock('@/services/reviews', () => ({ getMyReviews: vi.fn().mockResolvedValue([]) }))

describe('Dashboard CTA buttons', () => {
  beforeEach(() => navigateMock.mockClear())

  it('navigates once on a single click', async () => {
    renderWithProviders(<Dashboard />)
    await userEvent.click(screen.getByRole('button', { name: /add vehicle/i }))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith('/customer/vehicles')
  })

  it.each([
    ['Book a Service', '/customer/search'],
    ['Add Vehicle', '/customer/vehicles'],
  ])('double-click on %s pushes a single history entry', async (name, path) => {
    renderWithProviders(<Dashboard />)
    await userEvent.dblClick(screen.getByRole('button', { name: new RegExp(name, 'i') }))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith(path)
  })

  it('double-click on empty-state Find a Provider pushes a single history entry', async () => {
    renderWithProviders(<Dashboard />)
    await userEvent.dblClick(await screen.findByRole('button', { name: /find a provider/i }))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith('/customer/search')
  })
})
