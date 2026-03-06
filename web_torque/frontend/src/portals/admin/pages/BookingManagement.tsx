import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod/v4'
import { zodResolver } from '@hookform/resolvers/zod'
import { Eye } from 'lucide-react'
import { Card, Button, StatusBadge, Input, Modal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import {
  getBookings as getAdminBookings,
  overrideBookingStatus,
} from '@/services/admin'
import type { Booking } from '@/services/bookings'
import { formatINR, formatDate } from '@/hooks/useFormatters'

const overrideSchema = z.object({
  status: z.string().min(1, 'Status is required'),
  reason: z.string().min(5, 'Reason must be at least 5 characters'),
})

type OverrideFormData = z.infer<typeof overrideSchema>

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <Eye className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No bookings found</h3>
      <p className="text-sm text-content-secondary">Adjust your filters to see bookings.</p>
    </div>
  )
}

export default function BookingManagement() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit] = useState(10)
  const [statusFilter, setStatusFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [overrideBookingId, setOverrideBookingId] = useState<number | null>(null)
  const [viewBooking, setViewBooking] = useState<Booking | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['adminBookings', page, limit, statusFilter, dateFrom, dateTo],
    queryFn: () =>
      getAdminBookings({
        page,
        limit,
        status: statusFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
  })

  const overrideForm = useForm<OverrideFormData>({
    resolver: zodResolver(overrideSchema),
    defaultValues: { status: '', reason: '' },
  })

  const overrideMut = useMutation({
    mutationFn: (data: OverrideFormData) =>
      overrideBookingStatus(overrideBookingId!, data.status, data.reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminBookings'] })
      setOverrideBookingId(null)
      overrideForm.reset()
    },
  })

  const bookings = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Bookings</h1>

      {/* Filters */}
      <Card className="mb-4">
        <Card.Body>
          <div className="flex flex-wrap gap-3">
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Status</label>
              <select
                value={statusFilter}
                onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              >
                <option value="">All</option>
                <option value="pending">Pending</option>
                <option value="confirmed">Confirmed</option>
                <option value="in_progress">In Progress</option>
                <option value="awaiting_approval">Awaiting Approval</option>
                <option value="ready">Ready</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </div>
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Date From</label>
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => { setDateFrom(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              />
            </div>
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Date To</label>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => { setDateTo(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              />
            </div>
          </div>
        </Card.Body>
      </Card>

      {/* Table */}
      <Card>
        <div className="overflow-x-auto">
          {isLoading ? (
            <div className="p-4">
              <SkeletonList count={5} variant="table-row" />
            </div>
          ) : bookings.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">ID</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Customer</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Provider</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Service</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Amount</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Date</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {bookings.map((b: Booking) => (
                  <tr key={b.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-body">#{b.id}</td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">#{b.customer_id}</td>
                    <td className="px-4 py-3 text-content-body">
                      {b.provider?.business_name ?? `#${b.provider_id}`}
                    </td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      {b.service?.name ?? '-'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={b.status} />
                    </td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">{formatINR(b.repair_cost)}</td>
                    <td className="px-4 py-3 text-content-muted hidden lg:table-cell">{formatDate(b.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setViewBooking(b)}
                        >
                          <Eye className="h-3.5 w-3.5" /> View
                        </Button>
                        {b.status !== 'completed' && b.status !== 'cancelled' && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setOverrideBookingId(b.id)
                              overrideForm.reset()
                            }}
                          >
                            Override
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex flex-col sm:flex-row items-center gap-2 sm:justify-between mt-4">
          <p className="text-sm text-content-secondary">
            Page {page} of {totalPages} ({data?.total ?? 0} total)
          </p>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </div>
      )}

      {/* View Booking Modal */}
      <Modal
        open={!!viewBooking}
        onClose={() => setViewBooking(null)}
        title={viewBooking ? `Booking #${viewBooking.id}` : ''}
      >
        {viewBooking && (
          <div className="space-y-3 text-sm">
            <div className="flex justify-between">
              <span className="text-content-secondary">Status</span>
              <StatusBadge status={viewBooking.status} />
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Customer</span>
              <span className="text-content-body">#{viewBooking.customer_id}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Provider</span>
              <span className="text-content-body">
                {viewBooking.provider?.business_name ?? `#${viewBooking.provider_id}`}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Vehicle</span>
              <span className="text-content-body">
                {viewBooking.vehicle
                  ? `${viewBooking.vehicle.make} ${viewBooking.vehicle.model}`
                  : `#${viewBooking.vehicle_id}`}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Service</span>
              <span className="text-content-body">
                {viewBooking.service?.name ?? '-'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Booking Fee</span>
              <span className="text-content-body">{formatINR(viewBooking.booking_fee)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">GST</span>
              <span className="text-content-body">{formatINR(viewBooking.booking_fee_gst_amount)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Repair Cost</span>
              <span className="text-content-body">{formatINR(viewBooking.repair_cost)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Delivery Mode</span>
              <span className="text-content-body">{viewBooking.delivery_mode}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Scheduled</span>
              <span className="text-content-body">{formatDate(viewBooking.scheduled_at)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Created</span>
              <span className="text-content-body">{formatDate(viewBooking.created_at)}</span>
            </div>
          </div>
        )}
      </Modal>

      {/* Override Status Modal */}
      <Modal
        open={!!overrideBookingId}
        onClose={() => { setOverrideBookingId(null); overrideForm.reset() }}
        title="Override Booking Status"
        footer={
          <>
            <Button variant="secondary" onClick={() => { setOverrideBookingId(null); overrideForm.reset() }}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={overrideMut.isPending}
              onClick={overrideForm.handleSubmit((data) => overrideMut.mutate(data))}
            >
              Override
            </Button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
          <div>
            <label className="block text-sm font-medium text-content-body mb-1.5">
              New Status <span className="text-error">*</span>
            </label>
            <select
              className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand"
              {...overrideForm.register('status')}
            >
              <option value="">Select status</option>
              <option value="confirmed">Confirmed</option>
              <option value="in_progress">In Progress</option>
              <option value="ready">Ready</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
            {overrideForm.formState.errors.status && (
              <p className="mt-1 text-sm text-error">{overrideForm.formState.errors.status.message}</p>
            )}
          </div>
          <Input
            label="Reason"
            required
            placeholder="Explain why this override is needed"
            error={overrideForm.formState.errors.reason?.message}
            {...overrideForm.register('reason')}
          />
          {overrideMut.isError && (
            <p className="text-sm text-error">Override failed. Please try again.</p>
          )}
        </form>
      </Modal>
    </div>
  )
}
