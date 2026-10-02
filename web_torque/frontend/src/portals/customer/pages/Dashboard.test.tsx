import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/utils'
import Dashboard from './Dashboard'
import { getBookings } from '@/services/bookings'
import { getVehicles } from '@/services/customers'
import { getMyReviews } from '@/services/reviews'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async (orig) => ({
  ...(await orig<typeof import('react-router-dom')>()),
  useNavigate: () => navigateMock,
}))
vi.mock('@/services/bookings', () => ({ getBookings: vi.fn() }))
vi.mock('@/services/customers', () => ({ getVehicles: vi.fn() }))
vi.mock('@/services/reviews', () => ({ getMyReviews: vi.fn() }))

const emptyPage = { items: [], total: 0, page: 1, limit: 5, pages: 0 }

describe('Dashboard CTA buttons', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    vi.mocked(getBookings).mockReset()
    vi.mocked(getVehicles).mockReset()
    vi.mocked(getMyReviews).mockReset()
    vi.mocked(getBookings).mockResolvedValue(emptyPage)
    vi.mocked(getVehicles).mockResolvedValue([])
    vi.mocked(getMyReviews).mockResolvedValue([])
  })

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

describe('Customer Dashboard failure handling', () => {
  beforeEach(() => {
    vi.mocked(getBookings).mockReset()
    vi.mocked(getVehicles).mockReset()
    vi.mocked(getMyReviews).mockReset()
  })

  it('shows an error with Retry, not empty copy or zeros, when queries fail', async () => {
    vi.mocked(getBookings).mockRejectedValue(new Error('500'))
    vi.mocked(getVehicles).mockRejectedValue(new Error('500'))
    vi.mocked(getMyReviews).mockRejectedValue(new Error('404'))

    renderWithProviders(<Dashboard />)

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    expect(screen.queryByText('No bookings yet')).not.toBeInTheDocument()
    expect(screen.getAllByText('—')).toHaveLength(3)
    expect(screen.queryByText('0')).not.toBeInTheDocument()
  })

  it('shows empty copy and zero counts after a successful empty response', async () => {
    vi.mocked(getBookings).mockResolvedValue(emptyPage)
    vi.mocked(getVehicles).mockResolvedValue([])
    vi.mocked(getMyReviews).mockResolvedValue([])

    renderWithProviders(<Dashboard />)

    expect(await screen.findByText('No bookings yet')).toBeInTheDocument()
    expect(screen.getAllByText('0')).toHaveLength(3)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('Retry refetches bookings', async () => {
    vi.mocked(getBookings).mockRejectedValueOnce(new Error('500')).mockRejectedValueOnce(new Error('500'))
    vi.mocked(getBookings).mockResolvedValue(emptyPage)
    vi.mocked(getVehicles).mockResolvedValue([])
    vi.mocked(getMyReviews).mockResolvedValue([])

    renderWithProviders(<Dashboard />)
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('No bookings yet')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })
})
