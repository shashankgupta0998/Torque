import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  FileText,
  Download,
  Filter,
} from 'lucide-react'
import {
  Card,
  Button,
  Badge,
  Select,
  Skeleton,
  EmptyState,
  Modal,
} from '@/design-system'
import { getMonthlyInvoices } from '@/services/provider-portal'
import type { MonthlyInvoice } from '@/services/provider-portal'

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

function getMonthName(month: number): string {
  return new Date(2000, month - 1).toLocaleString('en-IN', { month: 'long' })
}

function InvoiceStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'paid':
      return <Badge variant="success">Paid</Badge>
    case 'overdue':
      return <Badge variant="error">Overdue</Badge>
    default:
      return <Badge variant="warning">Pending</Badge>
  }
}

const STATUS_FILTER_OPTIONS = [
  { value: 'all', label: 'All Statuses' },
  { value: 'pending', label: 'Pending' },
  { value: 'paid', label: 'Paid' },
  { value: 'overdue', label: 'Overdue' },
]

export default function InvoiceList() {
  const [statusFilter, setStatusFilter] = useState('all')
  const [selectedInvoice, setSelectedInvoice] = useState<MonthlyInvoice | null>(null)

  const invoicesQuery = useQuery<MonthlyInvoice[]>({
    queryKey: ['provider', 'monthly-invoices'],
    queryFn: getMonthlyInvoices,
  })

  const filteredInvoices = useMemo(() => {
    if (!invoicesQuery.data) return []
    if (statusFilter === 'all') return invoicesQuery.data
    return invoicesQuery.data.filter((inv) => inv.status === statusFilter)
  }, [invoicesQuery.data, statusFilter])

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-content-heading">Invoices</h1>
          <p className="text-sm text-content-secondary mt-1">
            Monthly invoice history with GST breakdown
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Filter className="h-4 w-4 text-content-muted shrink-0" />
          <Select
            options={STATUS_FILTER_OPTIONS}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full sm:w-40"
          />
        </div>
      </div>

      {invoicesQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} variant="table-row" />
          ))}
        </div>
      ) : !filteredInvoices.length ? (
        <Card>
          <EmptyState
            icon={<FileText className="h-7 w-7 text-content-muted" />}
            title="No invoices found"
            description={
              statusFilter !== 'all'
                ? `No ${statusFilter} invoices. Try clearing the filter.`
                : 'Monthly invoices will appear here as bookings are completed.'
            }
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-subtle">
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Invoice #
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden sm:table-cell">
                    Month
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden md:table-cell">
                    Bookings
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-content-secondary">
                    Amount (incl. GST)
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Status
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden lg:table-cell">
                    Due Date
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-content-secondary">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredInvoices.map((invoice) => (
                  <tr
                    key={invoice.id}
                    className="hover:bg-surface-subtle transition-colors duration-150 cursor-pointer"
                    onClick={() => setSelectedInvoice(invoice)}
                  >
                    <td className="px-4 py-3 font-medium text-content-heading">
                      {invoice.invoice_number}
                    </td>
                    <td className="px-4 py-3 text-content-body whitespace-nowrap hidden sm:table-cell">
                      {getMonthName(invoice.month)} {invoice.year}
                    </td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      {invoice.total_bookings}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold text-content-heading whitespace-nowrap">
                      {'\u20B9'}{formatINR(invoice.total_amount_with_gst)}
                    </td>
                    <td className="px-4 py-3">
                      <InvoiceStatusBadge status={invoice.status} />
                    </td>
                    <td className="px-4 py-3 text-content-body whitespace-nowrap hidden lg:table-cell">
                      {formatDate(invoice.due_date)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={(e) => {
                          e.stopPropagation()
                          setSelectedInvoice(invoice)
                        }}
                      >
                        View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Invoice Detail Modal */}
      <Modal
        open={selectedInvoice !== null}
        onClose={() => setSelectedInvoice(null)}
        title={`Invoice ${selectedInvoice?.invoice_number ?? ''}`}
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => setSelectedInvoice(null)}
            >
              Close
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                /* Download placeholder */
              }}
            >
              <Download className="h-4 w-4" />
              Download PDF
            </Button>
          </>
        }
      >
        {selectedInvoice && (
          <div className="space-y-5">
            {/* Header info */}
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-content-secondary">Period</p>
                <p className="text-base font-semibold text-content-heading">
                  {getMonthName(selectedInvoice.month)} {selectedInvoice.year}
                </p>
              </div>
              <InvoiceStatusBadge status={selectedInvoice.status} />
            </div>

            {/* Breakdown */}
            <div className="bg-surface-subtle rounded-lg p-4 space-y-3">
              <h3 className="text-sm font-semibold text-content-heading mb-3">
                GST Breakdown
              </h3>

              <div className="flex justify-between text-sm">
                <span className="text-content-body">Total Bookings Revenue</span>
                <span className="font-medium text-content-heading">
                  {'\u20B9'}{formatINR(selectedInvoice.total_revenue)}
                </span>
              </div>

              <div className="flex justify-between text-sm">
                <span className="text-content-body">Platform Fee</span>
                <span className="font-medium text-content-heading">
                  {'\u20B9'}{formatINR(selectedInvoice.platform_fee)}
                </span>
              </div>

              <div className="border-t border-border pt-2 space-y-2">
                <div className="flex justify-between text-sm">
                  <span className="text-content-secondary">CGST (9%)</span>
                  <span className="text-content-body">
                    {'\u20B9'}{formatINR(selectedInvoice.cgst_amount)}
                  </span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-content-secondary">SGST (9%)</span>
                  <span className="text-content-body">
                    {'\u20B9'}{formatINR(selectedInvoice.sgst_amount)}
                  </span>
                </div>
              </div>

              <div className="border-t border-border pt-2">
                <div className="flex justify-between text-sm">
                  <span className="text-content-body">Total (incl. GST)</span>
                  <span className="font-semibold text-content-heading">
                    {'\u20B9'}{formatINR(selectedInvoice.total_amount_with_gst)}
                  </span>
                </div>
              </div>

              <div className="border-t-2 border-brand pt-3">
                <div className="flex justify-between text-base">
                  <span className="font-semibold text-content-heading">
                    Net Payable
                  </span>
                  <span className="font-bold text-brand text-lg">
                    {'\u20B9'}{formatINR(selectedInvoice.net_payable)}
                  </span>
                </div>
              </div>
            </div>

            {/* Meta info */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <p className="text-xs text-content-muted">Total Bookings</p>
                <p className="text-sm font-medium text-content-body">
                  {selectedInvoice.total_bookings}
                </p>
              </div>
              <div>
                <p className="text-xs text-content-muted">Due Date</p>
                <p className="text-sm font-medium text-content-body">
                  {formatDate(selectedInvoice.due_date)}
                </p>
              </div>
              <div>
                <p className="text-xs text-content-muted">Invoice Date</p>
                <p className="text-sm font-medium text-content-body">
                  {formatDate(selectedInvoice.created_at)}
                </p>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
