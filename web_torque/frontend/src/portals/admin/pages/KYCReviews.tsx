import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, CheckCircle, XCircle } from 'lucide-react'
import { Card, Button, Badge, Input, Modal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getKYCReviews, reviewKYC } from '@/services/admin'
import type { KYCReview } from '@/services/admin'
import { formatDate } from '@/hooks/useFormatters'

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <ShieldCheck className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No KYC reviews found</h3>
      <p className="text-sm text-content-secondary">All KYC submissions have been reviewed.</p>
    </div>
  )
}

function getKycStatusBadge(status: string) {
  switch (status) {
    case 'approved':
      return <Badge variant="success">Approved</Badge>
    case 'rejected':
      return <Badge variant="error">Rejected</Badge>
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    default:
      return <Badge variant="default">{status}</Badge>
  }
}

export default function KYCReviews() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit] = useState(10)
  const [typeFilter, setTypeFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [rejectReviewId, setRejectReviewId] = useState<number | null>(null)
  const [rejectionReason, setRejectionReason] = useState('')

  const { data, isLoading } = useQuery({
    queryKey: ['adminKycReviews', page, limit, typeFilter, statusFilter],
    queryFn: () =>
      getKYCReviews({
        page,
        limit,
        type: typeFilter || undefined,
        status: statusFilter || undefined,
      }),
  })

  const approveMut = useMutation({
    mutationFn: (id: number) => reviewKYC(id, 'approved'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminKycReviews'] })
    },
  })

  const rejectMut = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      reviewKYC(id, 'rejected', reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminKycReviews'] })
      setRejectReviewId(null)
      setRejectionReason('')
    },
  })

  const reviews = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">KYC Reviews</h1>

      {/* Filters */}
      <Card className="mb-4">
        <Card.Body>
          <div className="flex flex-wrap gap-3">
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Type</label>
              <select
                value={typeFilter}
                onChange={(e) => { setTypeFilter(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              >
                <option value="">All</option>
                <option value="customer">Customer</option>
                <option value="driver">Driver</option>
              </select>
            </div>
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">Status</label>
              <select
                value={statusFilter}
                onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              >
                <option value="">All</option>
                <option value="pending">Pending</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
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
          ) : reviews.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">User</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Type</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Document</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Submitted</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {reviews.map((review: KYCReview) => (
                  <tr key={review.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3">
                      <div>
                        <p className="text-content-heading font-medium">{review.user_name}</p>
                        <p className="text-xs text-content-muted">#{review.user_id}</p>
                      </div>
                    </td>
                    <td className="px-4 py-3 hidden sm:table-cell">
                      <Badge variant={review.user_type === 'customer' ? 'info' : 'default'}>
                        {review.user_type}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-content-body capitalize hidden md:table-cell">
                      {review.document_type.replace(/_/g, ' ')}
                    </td>
                    <td className="px-4 py-3 text-content-muted hidden lg:table-cell">{formatDate(review.submitted_at)}</td>
                    <td className="px-4 py-3">{getKycStatusBadge(review.status)}</td>
                    <td className="px-4 py-3">
                      {review.status === 'pending' && (
                        <div className="flex items-center gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => approveMut.mutate(review.id)}
                            loading={approveMut.isPending}
                          >
                            <CheckCircle className="h-3.5 w-3.5 text-success" /> Approve
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setRejectReviewId(review.id)}
                          >
                            <XCircle className="h-3.5 w-3.5 text-error" /> Reject
                          </Button>
                        </div>
                      )}
                      {review.status === 'rejected' && review.rejection_reason && (
                        <span className="text-xs text-content-muted">
                          Reason: {review.rejection_reason}
                        </span>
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

      {/* Reject Modal */}
      <Modal
        open={!!rejectReviewId}
        onClose={() => { setRejectReviewId(null); setRejectionReason('') }}
        title="Reject KYC Submission"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => { setRejectReviewId(null); setRejectionReason('') }}
            >
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={rejectMut.isPending}
              disabled={!rejectionReason.trim()}
              onClick={() => {
                if (rejectReviewId && rejectionReason.trim()) {
                  rejectMut.mutate({ id: rejectReviewId, reason: rejectionReason })
                }
              }}
            >
              Reject
            </Button>
          </>
        }
      >
        <Input
          label="Rejection Reason"
          required
          placeholder="Explain why this submission is being rejected"
          value={rejectionReason}
          onChange={(e) => setRejectionReason(e.target.value)}
        />
      </Modal>
    </div>
  )
}
