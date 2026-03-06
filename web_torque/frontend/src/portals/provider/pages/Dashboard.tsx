import { useState, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  CalendarCheck,
  Clock,
  Wrench,
  IndianRupee,
  CheckCircle,
  XCircle,
  Activity,
} from 'lucide-react'
import {
  Card,
  Button,
  StatusBadge,
  Skeleton,
  EmptyState,
  Modal,
  Input,
} from '@/design-system'
import { cn } from '@/lib/utils'
import {
  getDashboardStats,
  getActivityFeed,
  getMyBookings,
  updateBookingStatus,
} from '@/services/provider-portal'
import type { DashboardStats, ActivityFeedItem } from '@/services/provider-portal'
import type { Booking } from '@/services/bookings'

function formatINR(amount: number): string {
  return amount.toLocaleString('en-IN')
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function formatTime(dateStr: string): string {
  return new Date(dateStr).toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

interface KpiCardProps {
  icon: React.ReactNode
  label: string
  value: string
  className?: string
}

function KpiCard({ icon, label, value, className }: KpiCardProps) {
  return (
    <Card className={cn('p-4 md:p-5', className)}>
      <div className="flex items-center gap-4">
        <div className="flex items-center justify-center h-12 w-12 rounded-lg bg-brand-light shrink-0">
          {icon}
        </div>
        <div className="min-w-0">
          <p className="text-sm text-content-secondary">{label}</p>
          <p className="text-2xl font-bold text-content-heading truncate">{value}</p>
        </div>
      </div>
    </Card>
  )
}

function KpiSkeleton() {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      {[1, 2, 3, 4].map((i) => (
        <Skeleton key={i} variant="card" className="h-24" />
      ))}
    </div>
  )
}

export default function Dashboard() {
  const queryClient = useQueryClient()
  const [rejectBookingId, setRejectBookingId] = useState<number | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  const statsQuery = useQuery<DashboardStats>({
    queryKey: ['provider', 'dashboard', 'stats'],
    queryFn: getDashboardStats,
  })

  const pendingQuery = useQuery({
    queryKey: ['provider', 'bookings', 'pending'],
    queryFn: () => getMyBookings({ status: 'pending', limit: 10 }),
  })

  const activityQuery = useQuery<ActivityFeedItem[]>({
    queryKey: ['provider', 'dashboard', 'activity'],
    queryFn: getActivityFeed,
  })

  const acceptMutation = useMutation({
    mutationFn: (id: number) => updateBookingStatus(id, 'confirmed'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['provider'] })
    },
  })

  const rejectMutation = useMutation({
    mutationFn: ({ id }: { id: number }) =>
      updateBookingStatus(id, 'cancelled'),
    onSuccess: () => {
      setRejectBookingId(null)
      setRejectReason('')
      queryClient.invalidateQueries({ queryKey: ['provider'] })
    },
  })

  const handleReject = useCallback(() => {
    if (rejectBookingId !== null) {
      rejectMutation.mutate({ id: rejectBookingId })
    }
  }, [rejectBookingId, rejectMutation])

  const stats = statsQuery.data

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-content-heading">Dashboard</h1>
        <p className="text-sm text-content-secondary mt-1">
          Overview of your service center activity
        </p>
      </div>

      {/* KPI Cards */}
      {statsQuery.isLoading ? (
        <KpiSkeleton />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <KpiCard
            icon={<CalendarCheck className="h-6 w-6 text-brand" />}
            label="Today's Bookings"
            value={String(stats?.todays_bookings ?? 0)}
          />
          <KpiCard
            icon={<Clock className="h-6 w-6 text-brand" />}
            label="Pending Acceptance"
            value={String(stats?.pending_acceptance ?? 0)}
          />
          <KpiCard
            icon={<Wrench className="h-6 w-6 text-brand" />}
            label="Active Jobs"
            value={String(stats?.active_jobs ?? 0)}
          />
          <KpiCard
            icon={<IndianRupee className="h-6 w-6 text-brand" />}
            label="Monthly Revenue"
            value={`\u20B9${formatINR(stats?.monthly_revenue ?? 0)}`}
          />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Booking Queue */}
        <div className="lg:col-span-2">
          <Card>
            <Card.Header>
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold text-content-heading">
                  Pending Bookings
                </h2>
                {pendingQuery.data && pendingQuery.data.total > 0 && (
                  <span className="text-xs font-medium text-content-secondary bg-surface-subtle px-2 py-1 rounded-full">
                    {pendingQuery.data.total} pending
                  </span>
                )}
              </div>
            </Card.Header>
            <Card.Body className="p-0">
              {pendingQuery.isLoading ? (
                <div className="p-4 space-y-3">
                  {[1, 2, 3].map((i) => (
                    <Skeleton key={i} variant="table-row" />
                  ))}
                </div>
              ) : !pendingQuery.data?.items.length ? (
                <EmptyState
                  title="No pending bookings"
                  description="New booking requests will appear here for your review."
                  className="py-8"
                />
              ) : (
                <ul className="divide-y divide-border">
                  {pendingQuery.data.items.map((booking: Booking) => (
                    <li key={booking.id} className="px-4 py-3 md:px-6 md:py-4">
                      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-sm font-semibold text-content-heading">
                              #{booking.id}
                            </span>
                            <StatusBadge status={booking.status} />
                          </div>
                          <p className="text-sm text-content-body mt-1">
                            {booking.vehicle
                              ? `${booking.vehicle.make} ${booking.vehicle.model} (${booking.vehicle.registration_number})`
                              : 'Vehicle info unavailable'}
                          </p>
                          <p className="text-xs text-content-secondary mt-0.5">
                            {booking.service?.name ?? 'Service'} &middot;{' '}
                            {formatDate(booking.scheduled_at)} at{' '}
                            {formatTime(booking.scheduled_at)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <Button
                            size="sm"
                            variant="primary"
                            loading={
                              acceptMutation.isPending &&
                              acceptMutation.variables === booking.id
                            }
                            onClick={() => acceptMutation.mutate(booking.id)}
                          >
                            <CheckCircle className="h-4 w-4" />
                            Accept
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => setRejectBookingId(booking.id)}
                          >
                            <XCircle className="h-4 w-4" />
                            Reject
                          </Button>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card.Body>
          </Card>
        </div>

        {/* Recent Activity */}
        <div>
          <Card>
            <Card.Header>
              <div className="flex items-center gap-2">
                <Activity className="h-5 w-5 text-content-secondary" />
                <h2 className="text-lg font-semibold text-content-heading">
                  Recent Activity
                </h2>
              </div>
            </Card.Header>
            <Card.Body className="p-0">
              {activityQuery.isLoading ? (
                <div className="p-4 space-y-3">
                  {[1, 2, 3, 4].map((i) => (
                    <Skeleton key={i} variant="text" lines={2} />
                  ))}
                </div>
              ) : !activityQuery.data?.length ? (
                <EmptyState
                  title="No recent activity"
                  description="Activity from bookings and services will show here."
                  className="py-8"
                />
              ) : (
                <ul className="divide-y divide-border max-h-96 overflow-y-auto">
                  {activityQuery.data.map((item) => (
                    <li key={item.id} className="px-4 py-3 md:px-6">
                      <p className="text-sm text-content-body">{item.message}</p>
                      <p className="text-xs text-content-muted mt-1">
                        {formatDate(item.timestamp)} at {formatTime(item.timestamp)}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </Card.Body>
          </Card>
        </div>
      </div>

      {/* Reject modal */}
      <Modal
        open={rejectBookingId !== null}
        onClose={() => {
          setRejectBookingId(null)
          setRejectReason('')
        }}
        title="Reject Booking"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setRejectBookingId(null)
                setRejectReason('')
              }}
              disabled={rejectMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={handleReject}
              loading={rejectMutation.isPending}
              disabled={!rejectReason.trim()}
            >
              Reject Booking
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <p className="text-sm text-content-secondary">
            Please provide a reason for rejecting this booking. The customer will
            receive a full refund.
          </p>
          <Input
            label="Reason for rejection"
            required
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="e.g., Fully booked for this time slot"
          />
        </div>
      </Modal>
    </div>
  )
}
