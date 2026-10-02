import { useSingleNavigate } from '@/hooks/useSingleNavigate'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Car, MessageSquare, Plus, Search } from 'lucide-react'
import { Button, Card, StatusBadge, Skeleton, EmptyState } from '@/design-system'
import { useAuthStore } from '@/stores/authStore'
import { getBookings } from '@/services/bookings'
import { getVehicles } from '@/services/customers'
import { getMyReviews } from '@/services/reviews'
import { format } from 'date-fns'

function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  return num.toLocaleString('en-IN')
}

export default function Dashboard() {
  const { user } = useAuthStore()
  const navigate = useSingleNavigate()

  const { data: activeBookings, isLoading: loadingBookings, isError: activeError } = useQuery({
    queryKey: ['bookings', 'active'],
    queryFn: () => getBookings({ status: 'pending' as never, page: 1, limit: 5 }),
  })

  const { data: allBookings, isLoading: loadingAllBookings, isError: recentError, refetch: refetchRecent } = useQuery({
    queryKey: ['bookings', 'recent'],
    queryFn: () => getBookings({ page: 1, limit: 5 }),
  })

  const { data: vehicles, isLoading: loadingVehicles, isError: vehiclesError } = useQuery({
    queryKey: ['vehicles'],
    queryFn: getVehicles,
  })

  const { data: reviews, isLoading: loadingReviews, isError: reviewsError } = useQuery({
    queryKey: ['reviews', 'mine'],
    queryFn: getMyReviews,
  })

  const isLoading = loadingBookings || loadingVehicles || loadingReviews || loadingAllBookings

  return (
    <div className="space-y-6">
      {/* Welcome message */}
      <div>
        <h1 className="text-2xl font-bold text-content-heading">
          Welcome back, {user?.full_name?.split(' ')[0] || 'there'}
        </h1>
        <p className="text-sm text-content-secondary mt-1">
          Here is an overview of your account.
        </p>
      </div>

      {/* Quick stats */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="bg-surface border border-border rounded-lg p-4">
              <Skeleton variant="text" lines={2} />
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <Card className="p-4 flex items-center gap-3">
            <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-brand-light">
              <CalendarDays className="h-5 w-5 text-brand" />
            </div>
            <div>
              <p className="text-2xl font-bold text-content-heading">
                {activeError ? '—' : (activeBookings?.total ?? 0)}
              </p>
              <p className="text-sm text-content-secondary">Active Bookings</p>
            </div>
          </Card>

          <Card className="p-4 flex items-center gap-3">
            <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-success-bg">
              <Car className="h-5 w-5 text-success" />
            </div>
            <div>
              <p className="text-2xl font-bold text-content-heading">
                {vehiclesError ? '—' : (vehicles?.length ?? 0)}
              </p>
              <p className="text-sm text-content-secondary">Vehicles</p>
            </div>
          </Card>

          <Card className="p-4 flex items-center gap-3">
            <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-warning-bg">
              <MessageSquare className="h-5 w-5 text-warning" />
            </div>
            <div>
              <p className="text-2xl font-bold text-content-heading">
                {reviewsError ? '—' : (reviews?.length ?? 0)}
              </p>
              <p className="text-sm text-content-secondary">Reviews Given</p>
            </div>
          </Card>
        </div>
      )}

      {/* Quick actions */}
      <div className="flex flex-wrap gap-3">
        <Button
          variant="primary"
          size="md"
          onClick={() => navigate('/customer/search')}
        >
          <Search className="h-4 w-4 mr-1" />
          Book a Service
        </Button>
        <Button
          variant="secondary"
          size="md"
          onClick={() => navigate('/customer/vehicles')}
        >
          <Plus className="h-4 w-4 mr-1" />
          Add Vehicle
        </Button>
      </div>

      {/* Recent bookings */}
      <div>
        <h2 className="text-lg font-semibold text-content-heading mb-3">
          Recent Bookings
        </h2>

        {loadingAllBookings ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="bg-surface border border-border rounded-lg p-4">
                <Skeleton variant="text" lines={3} />
              </div>
            ))}
          </div>
        ) : recentError ? (
          <div role="alert">
            <EmptyState
              title="Could not load your bookings"
              description="Something went wrong while fetching your bookings."
              action={{ label: 'Retry', onClick: () => void refetchRecent() }}
            />
          </div>
        ) : !allBookings?.items?.length ? (
          <EmptyState
            title="No bookings yet"
            description="Book your first service to see it here."
            action={{ label: 'Find a Provider', onClick: () => navigate('/customer/search') }}
          />
        ) : (
          <div className="space-y-3">
            {allBookings.items.map((booking) => (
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
          </div>
        )}
      </div>
    </div>
  )
}
