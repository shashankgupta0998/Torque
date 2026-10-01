import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/services/api', () => ({
  default: { get: vi.fn() },
}))

import api from '@/services/api'
import { getBookings } from './bookings'

describe('getBookings', () => {
  beforeEach(() => {
    vi.mocked(api.get).mockResolvedValue({
      data: {
        data: [],
        meta: { page: 2, page_size: 5, total: 0, total_pages: 0 },
      },
    })
  })

  it('calls GET /customers/me/bookings and sends limit as page_size', async () => {
    const result = await getBookings({ status: 'pending', page: 2, limit: 5 })

    expect(api.get).toHaveBeenCalledTimes(1)
    const [url, config] = vi.mocked(api.get).mock.calls[0]
    expect(url).toBe('/customers/me/bookings')
    expect(config?.params).toEqual({ status: 'pending', page: 2, page_size: 5 })
    expect(config?.params).not.toHaveProperty('limit')
    expect(result.limit).toBe(5)
  })
})
