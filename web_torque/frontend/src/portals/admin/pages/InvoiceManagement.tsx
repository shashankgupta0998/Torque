import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { FileText, CheckCircle } from 'lucide-react'
import { Card, Button, Badge, ConfirmModal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getInvoices, settleInvoice } from '@/services/admin'
import type { AdminInvoice } from '@/services/admin'
import { formatINR, formatDate } from '@/hooks/useFormatters'

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <FileText className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No invoices found</h3>
      <p className="text-sm text-content-secondary">Adjust your filters to see invoices.</p>
    </div>
  )
}

function getInvoiceStatusBadge(status: string) {
  switch (status) {
    case 'paid':
      return <Badge variant="success">Paid</Badge>
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    case 'cancelled':
      return <Badge variant="error">Cancelled</Badge>
    default:
      return <Badge variant="default">{status}</Badge>
  }
}

export default function InvoiceManagement() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit] = useState(10)
  const [statusFilter, setStatusFilter] = useState('')
  const [settleInvoiceId, setSettleInvoiceId] = useState<number | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['adminInvoices', page, limit, statusFilter],
    queryFn: () =>
      getInvoices({
        page,
        limit,
        status: statusFilter || undefined,
      }),
  })

  const settleMut = useMutation({
    mutationFn: (id: number) => settleInvoice(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminInvoices'] })
      setSettleInvoiceId(null)
    },
  })

  const invoices = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Invoices</h1>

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
                <option value="paid">Paid</option>
                <option value="cancelled">Cancelled</option>
              </select>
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
          ) : invoices.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Invoice #</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Provider</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Booking Fee</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">GST</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Total</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Created</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {invoices.map((inv: AdminInvoice) => (
                  <tr key={inv.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-heading font-medium">{inv.invoice_number}</td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">#{inv.provider_id}</td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">{formatINR(inv.booking_fee)}</td>
                    <td className="px-4 py-3 text-content-body hidden lg:table-cell">{formatINR(inv.booking_fee_gst_amount)}</td>
                    <td className="px-4 py-3 text-content-heading font-medium">{formatINR(inv.total_amount)}</td>
                    <td className="px-4 py-3">{getInvoiceStatusBadge(inv.status)}</td>
                    <td className="px-4 py-3 text-content-muted hidden md:table-cell">{formatDate(inv.created_at)}</td>
                    <td className="px-4 py-3">
                      {inv.status === 'pending' && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSettleInvoiceId(inv.id)}
                        >
                          <CheckCircle className="h-3.5 w-3.5" /> Settle
                        </Button>
                      )}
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

      {/* Settle Confirmation */}
      <ConfirmModal
        open={!!settleInvoiceId}
        onClose={() => setSettleInvoiceId(null)}
        onConfirm={() => {
          if (settleInvoiceId) {
            settleMut.mutate(settleInvoiceId)
          }
        }}
        title="Settle Invoice"
        description="Are you sure you want to mark this invoice as paid? This action records the payment as settled."
        confirmLabel="Mark as Paid"
        loading={settleMut.isPending}
      />
    </div>
  )
}
