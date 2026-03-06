import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod/v4'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle, MessageSquare, Send } from 'lucide-react'
import { Card, Button, Badge, Input, Modal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import {
  getDisputes,
  resolveDispute,
  getDisputeMessages,
  addDisputeMessage,
} from '@/services/admin'
import type { Dispute, DisputeMessage } from '@/services/admin'
import { formatDate, formatDateTime } from '@/hooks/useFormatters'
const resolveSchema = z.object({
  status: z.enum(['resolved', 'dismissed']),
  resolution_note: z.string().min(5, 'Resolution note must be at least 5 characters'),
})

type ResolveFormData = z.infer<typeof resolveSchema>

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <AlertTriangle className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No disputes found</h3>
      <p className="text-sm text-content-secondary">There are no disputes matching your filters.</p>
    </div>
  )
}

function getDisputeStatusBadge(status: string) {
  switch (status) {
    case 'open':
      return <Badge variant="error">Open</Badge>
    case 'under_review':
      return <Badge variant="warning">Under Review</Badge>
    case 'resolved':
      return <Badge variant="success">Resolved</Badge>
    case 'dismissed':
      return <Badge variant="default">Dismissed</Badge>
    default:
      return <Badge variant="default">{status}</Badge>
  }
}

function DisputeDetailModal({
  dispute,
  onClose,
  onResolve,
}: {
  dispute: Dispute | null
  onClose: () => void
  onResolve: (id: number) => void
}) {
  const queryClient = useQueryClient()
  const [newMessage, setNewMessage] = useState('')

  const { data: messages, isLoading: loadingMessages } = useQuery({
    queryKey: ['disputeMessages', dispute?.id],
    queryFn: () => getDisputeMessages(dispute!.id),
    enabled: !!dispute,
  })

  const addMessageMut = useMutation({
    mutationFn: (message: string) => addDisputeMessage(dispute!.id, message),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['disputeMessages', dispute?.id] })
      setNewMessage('')
    },
  })

  if (!dispute) return null

  return (
    <Modal open={!!dispute} onClose={onClose} title={`Dispute #${dispute.id}`}>
      <div className="space-y-4">
        {/* Dispute Info */}
        <div className="space-y-2 text-sm">
          <div className="flex justify-between">
            <span className="text-content-secondary">Status</span>
            {getDisputeStatusBadge(dispute.status)}
          </div>
          <div className="flex justify-between">
            <span className="text-content-secondary">Booking</span>
            <span className="text-content-body">#{dispute.booking_id}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-content-secondary">Raised By</span>
            <span className="text-content-body">
              #{dispute.raised_by_id} ({dispute.raised_by_role})
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-content-secondary">Created</span>
            <span className="text-content-body">{formatDate(dispute.created_at)}</span>
          </div>
        </div>

        {/* Reason */}
        <div className="bg-surface-subtle rounded-md p-3">
          <p className="text-xs text-content-secondary mb-1">Reason</p>
          <p className="text-sm text-content-body">{dispute.reason}</p>
        </div>

        {dispute.resolution_note && (
          <div className="bg-success-bg rounded-md p-3">
            <p className="text-xs text-content-secondary mb-1">Resolution</p>
            <p className="text-sm text-content-body">{dispute.resolution_note}</p>
          </div>
        )}

        {/* Messages Thread */}
        <div>
          <h3 className="text-sm font-medium text-content-heading mb-2 flex items-center gap-2">
            <MessageSquare className="h-4 w-4" /> Messages
          </h3>
          {loadingMessages ? (
            <SkeletonList count={2} variant="text" />
          ) : messages && messages.length > 0 ? (
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {messages.map((msg: DisputeMessage) => (
                <div
                  key={msg.id}
                  className="bg-surface border border-border rounded-md p-3"
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs font-medium text-content-heading">
                      #{msg.sender_id} ({msg.sender_role})
                    </span>
                    <span className="text-xs text-content-muted">
                      {formatDateTime(msg.created_at)}
                    </span>
                  </div>
                  <p className="text-sm text-content-body">{msg.message}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-content-muted">No messages yet.</p>
          )}

          {/* Add Message */}
          {dispute.status !== 'resolved' && dispute.status !== 'dismissed' && (
            <div className="flex gap-2 mt-3">
              <input
                type="text"
                placeholder="Type a message..."
                value={newMessage}
                onChange={(e) => setNewMessage(e.target.value)}
                className="flex-1 rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand placeholder:text-content-muted"
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && newMessage.trim()) {
                    addMessageMut.mutate(newMessage.trim())
                  }
                }}
              />
              <Button
                size="sm"
                disabled={!newMessage.trim()}
                loading={addMessageMut.isPending}
                onClick={() => {
                  if (newMessage.trim()) {
                    addMessageMut.mutate(newMessage.trim())
                  }
                }}
              >
                <Send className="h-4 w-4" />
              </Button>
            </div>
          )}
        </div>

        {/* Resolve Button */}
        {dispute.status !== 'resolved' && dispute.status !== 'dismissed' && (
          <div className="pt-2 border-t border-border">
            <Button
              className="w-full"
              onClick={() => onResolve(dispute.id)}
            >
              Resolve Dispute
            </Button>
          </div>
        )}
      </div>
    </Modal>
  )
}

export default function DisputeManagement() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit] = useState(10)
  const [statusFilter, setStatusFilter] = useState('')
  const [selectedDispute, setSelectedDispute] = useState<Dispute | null>(null)
  const [resolveId, setResolveId] = useState<number | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['adminDisputes', page, limit, statusFilter],
    queryFn: () =>
      getDisputes({
        page,
        limit,
        status: statusFilter || undefined,
      }),
  })

  const resolveForm = useForm<ResolveFormData>({
    resolver: zodResolver(resolveSchema),
    defaultValues: { status: 'resolved', resolution_note: '' },
  })

  const resolveMut = useMutation({
    mutationFn: (data: ResolveFormData) => resolveDispute(resolveId!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminDisputes'] })
      setResolveId(null)
      resolveForm.reset()
      setSelectedDispute(null)
    },
  })

  const disputes = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Disputes</h1>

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
                <option value="under_review">Under Review</option>
                <option value="resolved">Resolved</option>
                <option value="dismissed">Dismissed</option>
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
          ) : disputes.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">ID</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">Booking</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Raised By</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Reason</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Created</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {disputes.map((d: Dispute) => (
                  <tr key={d.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-body">#{d.id}</td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">#{d.booking_id}</td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      #{d.raised_by_id} <span className="text-content-muted">({d.raised_by_role})</span>
                    </td>
                    <td className="px-4 py-3 text-content-body max-w-xs truncate hidden md:table-cell">{d.reason}</td>
                    <td className="px-4 py-3">{getDisputeStatusBadge(d.status)}</td>
                    <td className="px-4 py-3 text-content-muted hidden lg:table-cell">{formatDate(d.created_at)}</td>
                    <td className="px-4 py-3">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setSelectedDispute(d)}
                      >
                        View
                      </Button>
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

      {/* Dispute Detail */}
      <DisputeDetailModal
        dispute={selectedDispute}
        onClose={() => setSelectedDispute(null)}
        onResolve={(id) => {
          setResolveId(id)
          setSelectedDispute(null)
          resolveForm.reset()
        }}
      />

      {/* Resolve Modal */}
      <Modal
        open={!!resolveId}
        onClose={() => { setResolveId(null); resolveForm.reset() }}
        title="Resolve Dispute"
        footer={
          <>
            <Button variant="secondary" onClick={() => { setResolveId(null); resolveForm.reset() }}>
              Cancel
            </Button>
            <Button
              loading={resolveMut.isPending}
              onClick={resolveForm.handleSubmit((data) => resolveMut.mutate(data))}
            >
              Submit
            </Button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
          <div>
            <label className="block text-sm font-medium text-content-body mb-1.5">
              Decision <span className="text-error">*</span>
            </label>
            <select
              className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand"
              {...resolveForm.register('status')}
            >
              <option value="resolved">Resolved</option>
              <option value="dismissed">Dismissed</option>
            </select>
          </div>
          <Input
            label="Resolution Notes"
            required
            placeholder="Describe the resolution or reason for dismissal"
            error={resolveForm.formState.errors.resolution_note?.message}
            {...resolveForm.register('resolution_note')}
          />
          {resolveMut.isError && (
            <p className="text-sm text-error">Failed to resolve dispute. Please try again.</p>
          )}
        </form>
      </Modal>
    </div>
  )
}
