import { useState, useMemo, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Search, MoreHorizontal, ChevronLeft, ChevronRight } from 'lucide-react'
import {
  Card,
  Button,
  StatusBadge,
  Tabs,
  Skeleton,
  EmptyState,
  ConfirmModal,
} from '@/design-system'
import { cn } from '@/lib/utils'
import { getMyBookings, updateBookingStatus } from '@/services/provider-portal'
import type { Booking, BookingStatus, PaginatedResponse } from '@/services/bookings'

function formatINR(amount: string | number): string {
  const num = typeof amount === 'string' ? parseFloat(amount) : amount
  return num.toLocaleString('en-IN')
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

type StatusTab = BookingStatus | 'all'

const STATUS_TABS: Array<{ key: StatusTab; label: string }> = [
  { key: 'pending', label: 'Pending' },
  { key: 'confirmed', label: 'Confirmed' },
  { key: 'in_progress', label: 'In Progress' },
  { key: 'completed', label: 'Completed' },
  { key: 'cancelled', label: 'Cancelled' },
]

interface StatusAction {
  label: string
  targetStatus: string
  variant: 'primary' | 'secondary' | 'danger'
  requiresConfirm: boolean
  confirmTitle?: string
  confirmDescription?: string
}

const STATUS_ACTIONS: Record<string, StatusAction[]> = {
  pending: [
    {
      label: 'Accept',
      targetStatus: 'confirmed',
      variant: 'primary',
      requiresConfirm: true,
      confirmTitle: 'Accept Booking',
      confirmDescription: 'Are you sure you want to accept this booking? The customer will be notified.',
    },
    {
      label: 'Reject',
      targetStatus: 'cancelled',
      variant: 'danger',
      requiresConfirm: true,
      confirmTitle: 'Reject Booking',
      confirmDescription: 'Rejecting this booking will trigger a full refund to the customer.',
    },
  ],
  confirmed: [
    {
      label: 'Start Work',
      targetStatus: 'in_progress',
      variant: 'primary',
      requiresConfirm: true,
      confirmTitle: 'Start Work',
      confirmDescription: 'Mark this booking as in progress? The customer will be notified.',
    },
  ],
  in_progress: [
    {
      label: 'Request Approval',
      targetStatus: 'awaiting_approval',
      variant: 'secondary',
      requiresConfirm: true,
      confirmTitle: 'Request Customer Approval',
      confirmDescription: 'This will send an updated quote to the customer for approval.',
    },
    {
      label: 'Mark Ready',
      targetStatus: 'ready',
      variant: 'primary',
      requiresConfirm: true,
      confirmTitle: 'Mark as Ready',
      confirmDescription: 'Mark this vehicle as ready for pickup? The customer will be notified.',
    },
  ],
  ready: [
    {
      label: 'Mark Complete',
      targetStatus: 'completed',
      variant: 'primary',
      requiresConfirm: true,
      confirmTitle: 'Complete Booking',
      confirmDescription: 'Mark this booking as completed? This action cannot be undone.',
    },
  ],
}

export default function BookingQueue() {
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<StatusTab>('pending')
  const [page, setPage] = useState(1)
  const [searchTerm, setSearchTerm] = useState('')
  const [actionModal, setActionModal] = useState<{
    bookingId: number
    action: StatusAction
  } | null>(null)
  const [actionsMenuId, setActionsMenuId] = useState<number | null>(null)

  const limit = 15

  const bookingsQuery = useQuery<PaginatedResponse<Booking>>({
    queryKey: ['provider', 'bookings', activeTab, page, limit],
    queryFn: () =>
      getMyBookings({
        status: activeTab === 'all' ? undefined : activeTab,
        page,
        limit,
      }),
  })

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      updateBookingStatus(id, status),
    onSuccess: () => {
      setActionModal(null)
      queryClient.invalidateQueries({ queryKey: ['provider', 'bookings'] })
      queryClient.invalidateQueries({ queryKey: ['provider', 'dashboard'] })
    },
  })

  const handleTabChange = useCallback((key: string) => {
    setActiveTab(key as StatusTab)
    setPage(1)
  }, [])

  const handleAction = useCallback((bookingId: number, action: StatusAction) => {
    setActionsMenuId(null)
    if (action.requiresConfirm) {
      setActionModal({ bookingId, action })
    } else {
      statusMutation.mutate({ id: bookingId, status: action.targetStatus })
    }
  }, [statusMutation])

  const filteredBookings = useMemo(() => {
    if (!bookingsQuery.data?.items) return []
    if (!searchTerm.trim()) return bookingsQuery.data.items
    const term = searchTerm.toLowerCase()
    return bookingsQuery.data.items.filter(
      (b) =>
        String(b.id).includes(term) ||
        b.vehicle?.registration_number?.toLowerCase().includes(term) ||
        b.vehicle?.make?.toLowerCase().includes(term) ||
        b.vehicle?.model?.toLowerCase().includes(term) ||
        b.service?.name?.toLowerCase().includes(term),
    )
  }, [bookingsQuery.data, searchTerm])

  const totalPages = bookingsQuery.data?.pages ?? 1

  const tabContent = (
    <div className="space-y-4">
      {/* Search */}
      <div className="flex items-center gap-3">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-content-muted" />
          <input
            type="text"
            placeholder="Search by ID, vehicle, or service..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className={cn(
              'block w-full rounded-md pl-9 pr-3 py-2 text-sm',
              'bg-surface-input text-content-body',
              'border border-border',
              'placeholder:text-content-muted',
              'focus:outline-none focus:ring-2 focus:ring-brand focus:border-brand',
              'transition-colors duration-150',
            )}
          />
        </div>
      </div>

      {/* Table */}
      {bookingsQuery.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} variant="table-row" />
          ))}
        </div>
      ) : !filteredBookings.length ? (
        <EmptyState
          title="No bookings found"
          description={
            searchTerm
              ? 'Try adjusting your search terms.'
              : `No ${activeTab !== 'all' ? activeTab.replace('_', ' ') : ''} bookings at the moment.`
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-subtle">
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Booking ID
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden sm:table-cell">
                    Vehicle
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden md:table-cell">
                    Service
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden lg:table-cell">
                    Scheduled
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden md:table-cell">
                    Amount
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Status
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-content-secondary">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredBookings.map((booking) => {
                  const actions = STATUS_ACTIONS[booking.status] ?? []

                  return (
                    <tr
                      key={booking.id}
                      className="hover:bg-surface-subtle transition-colors duration-150"
                    >
                      <td className="px-4 py-3 font-medium text-content-heading">
                        #{booking.id}
                      </td>
                      <td className="px-4 py-3 text-content-body hidden sm:table-cell">
                        {booking.vehicle ? (
                          <div>
                            <span>
                              {booking.vehicle.make} {booking.vehicle.model}
                            </span>
                            <p className="text-xs text-content-muted">
                              {booking.vehicle.registration_number}
                            </p>
                          </div>
                        ) : (
                          <span className="text-content-muted">-</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-content-body hidden md:table-cell">
                        {booking.service?.name ?? '-'}
                      </td>
                      <td className="px-4 py-3 text-content-body whitespace-nowrap hidden lg:table-cell">
                        <div>
                          {formatDate(booking.scheduled_at)}
                          <p className="text-xs text-content-muted">
                            {formatTime(booking.scheduled_at)}
                          </p>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-content-body whitespace-nowrap hidden md:table-cell">
                        {'\u20B9'}{formatINR(booking.repair_cost)}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={booking.status} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        {actions.length > 0 && (
                          <div className="relative inline-block">
                            <button
                              type="button"
                              onClick={() =>
                                setActionsMenuId(
                                  actionsMenuId === booking.id ? null : booking.id,
                                )
                              }
                              className="p-1.5 rounded-md text-content-secondary hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
                              aria-label="Actions"
                            >
                              <MoreHorizontal className="h-4 w-4" />
                            </button>
                            {actionsMenuId === booking.id && (
                              <>
                                <div
                                  className="fixed inset-0 z-10"
                                  onClick={() => setActionsMenuId(null)}
                                />
                                <div className="absolute right-0 mt-1 w-44 bg-surface border border-border rounded-lg shadow-lg py-1 z-20">
                                  {actions.map((action) => (
                                    <button
                                      key={action.targetStatus}
                                      type="button"
                                      onClick={() =>
                                        handleAction(booking.id, action)
                                      }
                                      className={cn(
                                        'w-full text-left px-4 py-2 text-sm transition-colors duration-150',
                                        action.variant === 'danger'
                                          ? 'text-error hover:bg-error-bg'
                                          : 'text-content-body hover:bg-surface-subtle',
                                      )}
                                    >
                                      {action.label}
                                    </button>
                                  ))}
                                </div>
                              </>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex flex-col sm:flex-row items-center gap-2 sm:justify-between px-4 py-3 border-t border-border">
              <p className="text-sm text-content-secondary">
                Page {page} of {totalPages} ({bookingsQuery.data?.total ?? 0}{' '}
                bookings)
              </p>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-4 w-4" />
                  Prev
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}
        </Card>
      )}
    </div>
  )

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-content-heading">Bookings</h1>
        <p className="text-sm text-content-secondary mt-1">
          Manage all your booking requests and active jobs
        </p>
      </div>

      <Tabs
        tabs={STATUS_TABS.map((t) => ({
          key: t.key,
          label: t.label,
          content: tabContent,
        }))}
        defaultTab="pending"
        onChange={handleTabChange}
      />

      {/* Action confirmation modal */}
      <ConfirmModal
        open={actionModal !== null}
        onClose={() => setActionModal(null)}
        onConfirm={() => {
          if (actionModal) {
            statusMutation.mutate({
              id: actionModal.bookingId,
              status: actionModal.action.targetStatus,
            })
          }
        }}
        title={actionModal?.action.confirmTitle ?? 'Confirm Action'}
        description={actionModal?.action.confirmDescription}
        confirmLabel={actionModal?.action.label ?? 'Confirm'}
        confirmVariant={actionModal?.action.variant === 'danger' ? 'danger' : 'primary'}
        loading={statusMutation.isPending}
      />
    </div>
  )
}
