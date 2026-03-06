import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ScrollText } from 'lucide-react'
import { Card, Button, Badge } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getLogs } from '@/services/admin'
import type { AdminLog } from '@/services/admin'
import { formatDateTime } from '@/hooks/useFormatters'

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <ScrollText className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No audit logs found</h3>
      <p className="text-sm text-content-secondary">Adjust your filters to see logs.</p>
    </div>
  )
}

function getResultBadge(result: string) {
  switch (result) {
    case 'success':
      return <Badge variant="success">Success</Badge>
    case 'failed':
      return <Badge variant="error">Failed</Badge>
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    default:
      return <Badge variant="default">{result}</Badge>
  }
}

export default function AuditLogs() {
  const [page, setPage] = useState(1)
  const [limit] = useState(20)
  const [entityTypeFilter, setEntityTypeFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const { data, isLoading } = useQuery({
    queryKey: ['adminLogs', page, limit, entityTypeFilter, dateFrom, dateTo],
    queryFn: () =>
      getLogs({
        page,
        limit,
        entity_type: entityTypeFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
  })

  const logs = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Audit Logs</h1>

      {/* Filters */}
      <Card className="mb-4">
        <Card.Body>
          <div className="flex flex-wrap gap-3">
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Entity Type</label>
              <select
                value={entityTypeFilter}
                onChange={(e) => { setEntityTypeFilter(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              >
                <option value="">All</option>
                <option value="booking">Booking</option>
                <option value="provider">Provider</option>
                <option value="user">User</option>
                <option value="config">Config</option>
                <option value="dispute">Dispute</option>
                <option value="invoice">Invoice</option>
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
              <SkeletonList count={8} variant="table-row" />
            </div>
          ) : logs.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Timestamp</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Admin</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Action</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Entity Type</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Entity ID</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Result</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log: AdminLog) => (
                  <tr key={log.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-muted whitespace-nowrap hidden md:table-cell">
                      {formatDateTime(log.created_at)}
                    </td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">
                      {log.admin?.full_name ?? `#${log.admin_id}`}
                    </td>
                    <td className="px-4 py-3">
                      <code className="text-xs bg-surface-subtle px-1.5 py-0.5 rounded text-content-heading font-mono">
                        {log.action}
                      </code>
                    </td>
                    <td className="px-4 py-3 text-content-body capitalize">{log.entity_type}</td>
                    <td className="px-4 py-3 text-content-body hidden lg:table-cell">#{log.entity_id}</td>
                    <td className="px-4 py-3">{getResultBadge(log.result)}</td>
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
    </div>
  )
}
