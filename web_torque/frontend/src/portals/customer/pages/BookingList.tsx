import { useState } from 'react'
import { useSingleNavigate } from '@/hooks/useSingleNavigate'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays } from 'lucide-react'
import { Card, StatusBadge, Tabs, Skeleton, EmptyState, Button } from '@/design-system'
import { getBookings, type BookingStatus } from '@/services/bookings'
import { format } from 'date-fns'

function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  return num.toLocaleString('en-IN')
}

const ACTIVE_STATUSES: BookingStatus[] = ['pending', 'confirmed', 'in_progress', 'awaiting_approval', 'ready']
const PAST_STATUSES: BookingStatus[] = ['completed', 'cancelled']

function BookingListContent({
  statuses,
  tab,
}: {
  statuses: BookingStatus[]
  tab: string
}) {
  const navigate = useSingleNavigate()
  const [page, setPage] = useState(1)
  const limit = 10

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['bookings', tab, page],
    queryFn: () => getBookings({ page, limit }),
  })

  const filteredItems = data?.items?.filter((b) => statuses.includes(b.status)) ?? []

  if (isLoading) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map((i) => (
          <div key={i} className="bg-surface border border-border rounded-lg p-4">
            <Skeleton variant="text" lines={3} />
          </div>
        ))}
      </div>
    )
  }

  if (isError) {
    return (
      <div role="alert">
        <EmptyState
          title="Could not load your bookings"
          description="Something went wrong while fetching your bookings."
          action={{ label: 'Retry', onClick: () => void refetch() }}
        />
      </div>
    )
  }

  if (filteredItems.length === 0) {
    return (
      <EmptyState
        icon={<CalendarDays className="h-7 w-7 text-content-muted" />}
        title={tab === 'active' ? 'No active bookings' : 'No past bookings'}
        description={
          tab === 'active'
            ? 'When you book a service, it will appear here.'
            : 'Completed and cancelled bookings will show here.'
        }
        action={
          tab === 'active'
            ? { label: 'Book a Service', onClick: () => navigate('/customer/search') }
            : undefined
        }
      />
    )
  }

  const totalPages = data?.pages ?? 1

  return (
    <div className="space-y-3">
      {filteredItems.map((booking) => (
        <Card
          key={booking.id}
          interactive
          className="p-4 cursor-pointer"
          onClick={() => navigate(`/customer/bookings/${booking.id}`)}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 mb-1">
                <StatusBadge status={booking.status} />
                <span className="text-xs text-content-muted">
                  #{booking.id}
                </span>
              </div>
              <p className="text-sm font-medium text-content-heading truncate">
                {booking.provider?.business_name || `Provider #${booking.provider_id}`}
              </p>
              <p className="text-sm text-content-secondary truncate">
                {booking.service?.name || 'Service'} &middot;{' '}
                {booking.vehicle?.make} {booking.vehicle?.model}
                {booking.vehicle?.registration_number
                  ? ` (${booking.vehicle.registration_number})`
                  : ''}
              </p>
              <p className="text-xs text-content-muted mt-1">
                {format(new Date(booking.scheduled_at), 'dd MMM yyyy, hh:mm a')}
              </p>
            </div>
            <div className="text-right shrink-0">
              <p className="text-sm font-semibold text-content-heading">
                &#8377;{formatINR(booking.repair_cost)}
              </p>
            </div>
          </div>
        </Card>
      ))}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 pt-4">
          <Button
            variant="ghost"
            size="sm"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            Previous
          </Button>
          <span className="text-sm text-content-secondary">
            Page {page} of {totalPages}
          </span>
          <Button
            variant="ghost"
            size="sm"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  )
}

export default function BookingList() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-content-heading">My Bookings</h1>

      <Tabs
        tabs={[
          {
            key: 'active',
            label: 'Active',
            content: <BookingListContent statuses={ACTIVE_STATUSES} tab="active" />,
          },
          {
            key: 'past',
            label: 'Past',
            content: <BookingListContent statuses={PAST_STATUSES} tab="past" />,
          },
        ]}
        defaultTab="active"
      />
    </div>
  )
}
