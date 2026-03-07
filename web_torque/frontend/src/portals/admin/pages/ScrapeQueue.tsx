/**
 * ScrapeQueue — MOD-023A, TASK-V1.1-012
 *
 * Admin page showing vehicle data scrape approval queue.
 * Admins can review diffs, edit inline, and approve/reject scraped data.
 */

import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCircle, XCircle, Eye, FileText, Clock } from 'lucide-react'

import { Button, Card, Badge, Modal, StatusBadge, SkeletonList, EmptyState } from '@/design-system'
import {
  getScrapeQueue,
  actionScrapeQueueItem,
  type ScrapeQueueItem,
} from '@/services/admin'
import { PaginationMeta } from '@/design-system'

export default function ScrapeQueue() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState<string>('pending')
  const [selectedItem, setSelectedItem] = useState<ScrapeQueueItem | null>(null)
  const [showReviewModal, setShowReviewModal] = useState(false)
  const [adminNotes, setAdminNotes] = useState('')

  const limit = 20

  const { data, isLoading } = useQuery({
    queryKey: ['adminScrapeQueue', page, limit, statusFilter],
    queryFn: () => getScrapeQueue({ page, page_size: limit, status: statusFilter }),
  })

  const items = data?.items ?? []
  const totalPages = data?.pages ?? 0

  const approveMut = useMutation({
    mutationFn: (id: number) =>
      actionScrapeQueueItem(id, 'approve', { admin_notes: adminNotes || undefined }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminScrapeQueue'] })
      setShowReviewModal(false)
      setSelectedItem(null)
      setAdminNotes('')
    },
  })

  const rejectMut = useMutation({
    mutationFn: (id: number) =>
      actionScrapeQueueItem(id, 'reject', { admin_notes: adminNotes || undefined }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminScrapeQueue'] })
      setShowReviewModal(false)
      setSelectedItem(null)
      setAdminNotes('')
    },
  })

  const openReview = (item: ScrapeQueueItem) => {
    setSelectedItem(item)
    setAdminNotes('')
    setShowReviewModal(true)
  }

  return (
    <div>
      {/* Title */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-semibold text-content-heading">Vehicle Data Review</h1>
      </div>

      {/* Filters */}
      <Card className="mb-4">
        <div className="p-4">
          <div className="flex flex-wrap gap-3">
            <div className="w-full sm:w-auto sm:min-w-[160px]">
              <label className="block text-xs text-content-secondary mb-1">Status</label>
              <select
                className="w-full rounded-md border border-border bg-surface text-content-body text-sm px-3 py-2"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value)
                  setPage(1)
                }}
              >
                <option value="pending">Pending</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
                <option value="">All</option>
              </select>
            </div>
          </div>
        </div>
      </Card>

      {/* Table */}
      <Card>
        <div className="overflow-x-auto">
          {isLoading ? (
            <div className="p-4">
              <SkeletonList count={5} variant="table-row" />
            </div>
          ) : items.length === 0 ? (
            <div className="p-8">
              <EmptyState
                icon={<FileText className="h-12 w-12" />}
                title="No items in queue"
                description={
                  statusFilter === 'pending'
                    ? 'No vehicle data updates are waiting for review.'
                    : 'No items match the selected filter.'
                }
              />
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left p-3 text-content-secondary font-medium">ID</th>
                  <th className="text-left p-3 text-content-secondary font-medium">Vehicle</th>
                  <th className="text-left p-3 text-content-secondary font-medium hidden sm:table-cell">Source</th>
                  <th className="text-left p-3 text-content-secondary font-medium hidden md:table-cell">Changes</th>
                  <th className="text-left p-3 text-content-secondary font-medium">Status</th>
                  <th className="text-left p-3 text-content-secondary font-medium hidden lg:table-cell">Date</th>
                  <th className="text-left p-3 text-content-secondary font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const changeCount = Object.keys(item.diff_data).length
                  const vehicleName = [item.make, item.model, item.year].filter(Boolean).join(' ')

                  return (
                    <tr
                      key={item.id}
                      className="border-b border-border hover:bg-surface-subtle transition-colors duration-150"
                    >
                      <td className="p-3 text-content-body">#{item.id}</td>
                      <td className="p-3">
                        <div className="font-medium text-content-heading">
                          {vehicleName || 'Unknown Vehicle'}
                        </div>
                        {item.vehicle_document_id ? (
                          <span className="text-xs text-content-muted">Update to doc #{item.vehicle_document_id}</span>
                        ) : (
                          <span className="text-xs text-brand">New document</span>
                        )}
                      </td>
                      <td className="p-3 hidden sm:table-cell">
                        <Badge variant="secondary">{item.source_type || 'unknown'}</Badge>
                      </td>
                      <td className="p-3 hidden md:table-cell text-content-body">
                        {changeCount} field{changeCount !== 1 ? 's' : ''}
                      </td>
                      <td className="p-3">
                        <StatusBadge status={item.status} />
                      </td>
                      <td className="p-3 hidden lg:table-cell text-content-muted text-xs">
                        {new Date(item.created_at).toLocaleDateString('en-IN')}
                      </td>
                      <td className="p-3">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => openReview(item)}
                        >
                          <Eye className="h-4 w-4" />
                          <span className="hidden sm:inline ml-1">Review</span>
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex flex-col sm:flex-row items-center gap-2 sm:justify-between mt-4">
          <p className="text-sm text-content-secondary">
            Page {page} of {totalPages}
          </p>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => setPage(page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}

      {/* Review Modal */}
      <Modal
        open={showReviewModal}
        onClose={() => {
          setShowReviewModal(false)
          setSelectedItem(null)
        }}
        title={
          selectedItem
            ? `Review: ${[selectedItem.make, selectedItem.model, selectedItem.year].filter(Boolean).join(' ')}`
            : 'Review Item'
        }
        footer={
          selectedItem?.status === 'pending' ? (
            <>
              <Button
                variant="secondary"
                onClick={() => {
                  setShowReviewModal(false)
                  setSelectedItem(null)
                }}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                loading={rejectMut.isPending}
                onClick={() => selectedItem && rejectMut.mutate(selectedItem.id)}
              >
                <XCircle className="h-4 w-4 mr-1" />
                Reject
              </Button>
              <Button
                loading={approveMut.isPending}
                onClick={() => selectedItem && approveMut.mutate(selectedItem.id)}
              >
                <CheckCircle className="h-4 w-4 mr-1" />
                Approve
              </Button>
            </>
          ) : (
            <Button
              variant="secondary"
              onClick={() => {
                setShowReviewModal(false)
                setSelectedItem(null)
              }}
            >
              Close
            </Button>
          )
        }
      >
        {selectedItem && (
          <div className="space-y-4">
            {/* Source info */}
            <div className="flex flex-wrap gap-2">
              <Badge variant="secondary">{selectedItem.source_type}</Badge>
              {selectedItem.vehicle_document_id ? (
                <Badge variant="info">Update</Badge>
              ) : (
                <Badge variant="success">New Document</Badge>
              )}
            </div>

            {selectedItem.source_url && (
              <p className="text-xs text-content-muted break-all">
                Source: {selectedItem.source_url}
              </p>
            )}

            {/* Diff View */}
            <div>
              <h3 className="text-sm font-semibold text-content-heading mb-2">Changes</h3>
              <div className="space-y-2 max-h-[300px] overflow-y-auto">
                {Object.entries(selectedItem.diff_data).map(([key, value]) => {
                  const change = value as { action: string; old: unknown; new: unknown }
                  return (
                    <div
                      key={key}
                      className="border border-border rounded-md p-3 bg-surface-subtle"
                    >
                      <div className="flex items-center gap-2 mb-1">
                        <span className="font-medium text-content-heading text-sm">{key}</span>
                        <Badge
                          variant={
                            change.action === 'added'
                              ? 'success'
                              : change.action === 'removed'
                                ? 'danger'
                                : 'warning'
                          }
                        >
                          {change.action}
                        </Badge>
                      </div>
                      {change.action === 'modified' && (
                        <div className="text-xs space-y-1">
                          <div className="text-error line-through">
                            {typeof change.old === 'object' ? JSON.stringify(change.old) : String(change.old)}
                          </div>
                          <div className="text-success">
                            {typeof change.new === 'object' ? JSON.stringify(change.new) : String(change.new)}
                          </div>
                        </div>
                      )}
                      {change.action === 'added' && (
                        <div className="text-xs text-success">
                          {typeof change.new === 'object' ? JSON.stringify(change.new, null, 2) : String(change.new)}
                        </div>
                      )}
                      {change.action === 'removed' && (
                        <div className="text-xs text-error line-through">
                          {typeof change.old === 'object' ? JSON.stringify(change.old) : String(change.old)}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Admin notes */}
            {selectedItem.status === 'pending' && (
              <div>
                <label className="block text-sm font-medium text-content-heading mb-1">
                  Notes (optional)
                </label>
                <textarea
                  className="w-full rounded-md border border-border bg-surface text-content-body text-sm px-3 py-2 min-h-[80px]"
                  placeholder="Add notes about your decision..."
                  value={adminNotes}
                  onChange={(e) => setAdminNotes(e.target.value)}
                />
              </div>
            )}

            {/* Show existing notes for reviewed items */}
            {selectedItem.admin_notes && selectedItem.status !== 'pending' && (
              <div className="bg-surface-subtle border border-border rounded-md p-3">
                <p className="text-xs text-content-secondary mb-1">Admin Notes</p>
                <p className="text-sm text-content-body">{selectedItem.admin_notes}</p>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
