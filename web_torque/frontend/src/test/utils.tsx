import type { ReactElement } from 'react'
import { render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

/**
 * Render a page/component the way the app does: inside React Query + Router.
 * Retries are off so a mocked failing request fails immediately (no 3x retry delay).
 *
 * Mock API calls at the service-module level, e.g.:
 *   vi.mock('@/services/bookings', () => ({ getBookings: vi.fn().mockRejectedValue(new Error('500')) }))
 */
export function renderWithProviders(ui: ReactElement, { route = '/' }: { route?: string } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}
