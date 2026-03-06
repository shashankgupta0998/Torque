import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Scale, Eye } from 'lucide-react'
import { Card, Button, Badge, Input, Modal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import {
  getReconciliationAlerts,
  resolveReconciliationAlert,
} from '@/services/admin'
import type { ReconciliationAlert } from '@/services/admin'
import { formatINR, formatDate } from '@/hooks/useFormatters'

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <Scale className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No alerts found</h3>
      <p className="text-sm text-content-secondary">There are no reconciliation alerts matching your filters.</p>
    </div>
  )
}

function getAlertStatusBadge(status: string) {
  switch (status) {
    case 'open':
      return <Badge variant="error">Open</Badge>
    case 'resolved':
      return <Badge variant="success">Resolved</Badge>
    default:
      return <Badge variant="default">{status}</Badge>
  }
}

export default function ReconciliationAlerts() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit] = useState(10)
  const [statusFilter, setStatusFilter] = useState('')
  const [resolveAlertId, setResolveAlertId] = useState<number | null>(null)
  const [resolutionNote, setResolutionNote] = useState('')
  const [viewAlert, setViewAlert] = useState<ReconciliationAlert | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['adminReconciliation', page, limit, statusFilter],
    queryFn: () =>
      getReconciliationAlerts({
        page,
        limit,
        status: statusFilter || undefined,
      }),
  })

  const resolveMut = useMutation({
    mutationFn: ({ id, note }: { id: number; note: string }) =>
      resolveReconciliationAlert(id, note),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminReconciliation'] })
      setResolveAlertId(null)
      setResolutionNote('')
    },
  })

  const alerts = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Reconciliation Alerts</h1>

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
                <option value="open">Open</option>
                <option value="resolved">Resolved</option>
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
          ) : alerts.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">ID</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Type</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Description</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Amount</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Created</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {alerts.map((alert: ReconciliationAlert) => (
                  <tr key={alert.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-body">#{alert.id}</td>
                    <td className="px-4 py-3 hidden sm:table-cell">
                      <code className="text-xs bg-surface-subtle px-1.5 py-0.5 rounded text-content-heading font-mono">
                        {alert.alert_type}
                      </code>
                    </td>
                    <td className="px-4 py-3 text-content-body max-w-xs truncate hidden md:table-cell">{alert.description}</td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      {alert.amount ? formatINR(alert.amount) : '-'}
                    </td>
                    <td className="px-4 py-3">{getAlertStatusBadge(alert.status)}</td>
                    <td className="px-4 py-3 text-content-muted hidden lg:table-cell">{formatDate(alert.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setViewAlert(alert)}
                        >
                          <Eye className="h-3.5 w-3.5" /> View
                        </Button>
                        {alert.status === 'open' && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setResolveAlertId(alert.id)}
                          >
                            Resolve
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

      {/* View Alert Detail */}
      <Modal
        open={!!viewAlert}
        onClose={() => setViewAlert(null)}
        title={viewAlert ? `Alert #${viewAlert.id}` : ''}
      >
        {viewAlert && (
          <div className="space-y-3 text-sm">
            <div className="flex justify-between">
              <span className="text-content-secondary">Status</span>
              {getAlertStatusBadge(viewAlert.status)}
            </div>
            <div className="flex justify-between">
              <span className="text-content-secondary">Type</span>
              <code className="text-xs bg-surface-subtle px-1.5 py-0.5 rounded text-content-heading font-mono">
                {viewAlert.alert_type}
              </code>
            </div>
            <div>
              <p className="text-content-secondary mb-1">Description</p>
              <p className="text-content-body">{viewAlert.description}</p>
            </div>
            {viewAlert.amount && (
              <div className="flex justify-between">
                <span className="text-content-secondary">Amount</span>
                <span className="text-content-heading font-medium">{formatINR(viewAlert.amount)}</span>
              </div>
            )}
            <div className="flex justify-between">
              <span className="text-content-secondary">Created</span>
              <span className="text-content-body">{formatDate(viewAlert.created_at)}</span>
            </div>
            {viewAlert.resolution_note && (
              <div className="bg-success-bg rounded-md p-3">
                <p className="text-xs text-content-secondary mb-1">Resolution Note</p>
                <p className="text-sm text-content-body">{viewAlert.resolution_note}</p>
              </div>
            )}
            {viewAlert.resolved_at && (
              <div className="flex justify-between">
                <span className="text-content-secondary">Resolved</span>
                <span className="text-content-body">{formatDate(viewAlert.resolved_at)}</span>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Resolve Modal */}
      <Modal
        open={!!resolveAlertId}
        onClose={() => { setResolveAlertId(null); setResolutionNote('') }}
        title="Resolve Alert"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => { setResolveAlertId(null); setResolutionNote('') }}
            >
              Cancel
            </Button>
            <Button
              loading={resolveMut.isPending}
              disabled={!resolutionNote.trim()}
              onClick={() => {
                if (resolveAlertId && resolutionNote.trim()) {
                  resolveMut.mutate({ id: resolveAlertId, note: resolutionNote })
                }
              }}
            >
              Resolve
            </Button>
          </>
        }
      >
        <Input
          label="Resolution Notes"
          required
          placeholder="Describe the resolution action taken"
          value={resolutionNote}
          onChange={(e) => setResolutionNote(e.target.value)}
        />
        {resolveMut.isError && (
          <p className="mt-2 text-sm text-error">Failed to resolve alert. Please try again.</p>
        )}
      </Modal>
    </div>
  )
}
