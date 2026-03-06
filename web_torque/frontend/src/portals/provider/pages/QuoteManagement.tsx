import { useState, useCallback, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import {
  MessageSquareQuote,
  Clock,
  ImageIcon,
  Send,
  ExternalLink,
} from 'lucide-react'
import {
  Card,
  Button,
  Input,
  Textarea,
  Badge,
  Tabs,
  Skeleton,
  EmptyState,
  Modal,
} from '@/design-system'
import { getMyQuoteRequests, respondToQuote } from '@/services/provider-portal'
import type { QuoteRequest, RespondToQuoteDTO } from '@/services/provider-portal'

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

function QuoteStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    case 'responded':
      return <Badge variant="info">Responded</Badge>
    case 'accepted':
      return <Badge variant="success">Accepted</Badge>
    case 'rejected':
      return <Badge variant="error">Rejected</Badge>
    case 'expired':
      return <Badge variant="default">Expired</Badge>
    default:
      return <Badge variant="default">{status}</Badge>
  }
}

const respondSchema = z.object({
  quoted_price: z
    .string()
    .min(1, 'Price is required')
    .regex(/^\d+(\.\d{1,2})?$/, 'Enter a valid price'),
  estimated_time: z.string().min(1, 'Estimated time is required'),
  notes: z.string().optional(),
})

type RespondForm = z.infer<typeof respondSchema>

export default function QuoteManagement() {
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState('pending')
  const [respondingQuote, setRespondingQuote] = useState<QuoteRequest | null>(null)
  const [viewingQuote, setViewingQuote] = useState<QuoteRequest | null>(null)

  const quotesQuery = useQuery<QuoteRequest[]>({
    queryKey: ['provider', 'quote-requests'],
    queryFn: getMyQuoteRequests,
  })

  const respondMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: RespondToQuoteDTO }) =>
      respondToQuote(id, payload),
    onSuccess: () => {
      setRespondingQuote(null)
      form.reset()
      queryClient.invalidateQueries({ queryKey: ['provider', 'quote-requests'] })
    },
  })

  const form = useForm<RespondForm>({
    resolver: zodResolver(respondSchema),
    defaultValues: { quoted_price: '', estimated_time: '', notes: '' },
  })

  const handleRespond = useCallback(
    (values: RespondForm) => {
      if (!respondingQuote) return
      respondMutation.mutate({
        id: respondingQuote.id,
        payload: {
          quoted_price: values.quoted_price,
          estimated_time: values.estimated_time,
          notes: values.notes,
        },
      })
    },
    [respondingQuote, respondMutation],
  )

  const filteredQuotes = useMemo(() => {
    if (!quotesQuery.data) return []
    if (activeTab === 'all') return quotesQuery.data
    return quotesQuery.data.filter((q) => q.status === activeTab)
  }, [quotesQuery.data, activeTab])

  const pendingCount = quotesQuery.data?.filter((q) => q.status === 'pending').length ?? 0
  const respondedCount = quotesQuery.data?.filter((q) => q.status === 'responded').length ?? 0
  const decidedCount =
    quotesQuery.data?.filter((q) => q.status === 'accepted' || q.status === 'rejected').length ?? 0

  const quoteList = (
    <div className="space-y-4 mt-1">
      {quotesQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} variant="card" className="h-36" />
          ))}
        </div>
      ) : !filteredQuotes.length ? (
        <Card>
          <EmptyState
            icon={<MessageSquareQuote className="h-7 w-7 text-content-muted" />}
            title="No quote requests"
            description={
              activeTab === 'pending'
                ? 'New custom quote requests from customers will appear here.'
                : `No ${activeTab} quote requests found.`
            }
          />
        </Card>
      ) : (
        filteredQuotes.map((quote) => (
          <Card key={quote.id}>
            <Card.Body>
              <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-semibold text-content-heading">
                      {quote.customer_name}
                    </span>
                    <QuoteStatusBadge status={quote.status} />
                  </div>

                  {quote.vehicle && (
                    <p className="text-xs text-content-muted mt-1">
                      {quote.vehicle.make} {quote.vehicle.model} ({quote.vehicle.registration_number})
                    </p>
                  )}

                  <p className="text-sm text-content-body mt-2">
                    {quote.description}
                  </p>

                  {/* Photos */}
                  {quote.photos.length > 0 && (
                    <div className="flex items-center gap-2 mt-2">
                      <ImageIcon className="h-4 w-4 text-content-muted" />
                      <span className="text-xs text-content-secondary">
                        {quote.photos.length} photo{quote.photos.length > 1 ? 's' : ''} attached
                      </span>
                      <button
                        type="button"
                        onClick={() => setViewingQuote(quote)}
                        className="text-xs text-brand hover:underline"
                      >
                        View
                      </button>
                    </div>
                  )}

                  {/* Show response if already responded */}
                  {quote.quoted_price && (
                    <div className="mt-3 bg-surface-subtle rounded-md p-3">
                      <p className="text-xs text-content-muted mb-1">Your Quote</p>
                      <div className="flex items-center gap-4">
                        <span className="text-sm font-semibold text-content-heading">
                          {'\u20B9'}{formatINR(quote.quoted_price)}
                        </span>
                        <span className="text-sm text-content-secondary">
                          <Clock className="inline h-3.5 w-3.5 mr-1" />
                          {quote.estimated_time}
                        </span>
                      </div>
                      {quote.provider_notes && (
                        <p className="text-xs text-content-secondary mt-1">
                          {quote.provider_notes}
                        </p>
                      )}
                    </div>
                  )}

                  <p className="text-xs text-content-muted mt-2">
                    Received: {formatDate(quote.created_at)} at {formatTime(quote.created_at)}
                  </p>
                </div>

                {/* Actions */}
                <div className="shrink-0 flex flex-col gap-2">
                  {quote.status === 'pending' && (
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => {
                        setRespondingQuote(quote)
                        form.reset({ quoted_price: '', estimated_time: '', notes: '' })
                      }}
                    >
                      <Send className="h-4 w-4" />
                      Respond
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setViewingQuote(quote)}
                  >
                    <ExternalLink className="h-4 w-4" />
                    Details
                  </Button>
                </div>
              </div>
            </Card.Body>
          </Card>
        ))
      )}
    </div>
  )

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-content-heading">Quote Requests</h1>
        <p className="text-sm text-content-secondary mt-1">
          Respond to custom service quote requests from customers
        </p>
      </div>

      <Tabs
        tabs={[
          {
            key: 'pending',
            label: `Pending (${pendingCount})`,
            content: quoteList,
          },
          {
            key: 'responded',
            label: `Responded (${respondedCount})`,
            content: quoteList,
          },
          {
            key: 'accepted',
            label: `Decided (${decidedCount})`,
            content: quoteList,
          },
        ]}
        defaultTab="pending"
        onChange={(key) => setActiveTab(key === 'accepted' ? 'accepted' : key)}
      />

      {/* Respond to Quote Modal */}
      <Modal
        open={respondingQuote !== null}
        onClose={() => {
          setRespondingQuote(null)
          form.reset()
        }}
        title="Respond to Quote Request"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setRespondingQuote(null)
                form.reset()
              }}
              disabled={respondMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={form.handleSubmit(handleRespond)}
              loading={respondMutation.isPending}
            >
              Send Quote
            </Button>
          </>
        }
      >
        {respondingQuote && (
          <div className="space-y-4">
            <div className="bg-surface-subtle rounded-lg p-3">
              <p className="text-sm font-medium text-content-heading">
                {respondingQuote.customer_name}
              </p>
              <p className="text-sm text-content-body mt-1">
                {respondingQuote.description}
              </p>
            </div>

            <form
              onSubmit={form.handleSubmit(handleRespond)}
              className="space-y-4"
            >
              <Input
                label="Quoted Price (INR)"
                required
                placeholder="e.g., 3500"
                error={form.formState.errors.quoted_price?.message}
                {...form.register('quoted_price')}
              />
              <Input
                label="Estimated Time"
                required
                placeholder="e.g., 2-3 hours, 1 day"
                error={form.formState.errors.estimated_time?.message}
                {...form.register('estimated_time')}
              />
              <Textarea
                label="Notes (optional)"
                placeholder="Any additional information for the customer..."
                error={form.formState.errors.notes?.message}
                {...form.register('notes')}
              />
              {respondMutation.isError && (
                <p className="text-sm text-error">
                  Failed to send quote. Please try again.
                </p>
              )}
            </form>
          </div>
        )}
      </Modal>

      {/* Quote Detail Modal */}
      <Modal
        open={viewingQuote !== null}
        onClose={() => setViewingQuote(null)}
        title="Quote Request Details"
        footer={
          <Button variant="secondary" onClick={() => setViewingQuote(null)}>
            Close
          </Button>
        }
      >
        {viewingQuote && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-base font-semibold text-content-heading">
                  {viewingQuote.customer_name}
                </p>
                {viewingQuote.vehicle && (
                  <p className="text-sm text-content-secondary">
                    {viewingQuote.vehicle.make} {viewingQuote.vehicle.model} ({viewingQuote.vehicle.registration_number})
                  </p>
                )}
              </div>
              <QuoteStatusBadge status={viewingQuote.status} />
            </div>

            <div>
              <p className="text-xs text-content-muted mb-1">Description</p>
              <p className="text-sm text-content-body">{viewingQuote.description}</p>
            </div>

            {/* Photos gallery */}
            {viewingQuote.photos.length > 0 && (
              <div>
                <p className="text-xs text-content-muted mb-2">Photos</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {viewingQuote.photos.map((url, idx) => (
                    <a
                      key={idx}
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block rounded-lg overflow-hidden border border-border aspect-square bg-surface-subtle"
                    >
                      <img
                        src={url}
                        alt={`Quote photo ${idx + 1}`}
                        className="w-full h-full object-cover"
                      />
                    </a>
                  ))}
                </div>
              </div>
            )}

            {/* Response info */}
            {viewingQuote.quoted_price && (
              <div className="bg-surface-subtle rounded-lg p-4 space-y-2">
                <p className="text-xs text-content-muted">Your Response</p>
                <div className="flex items-center gap-4">
                  <div>
                    <p className="text-xs text-content-muted">Quoted Price</p>
                    <p className="text-lg font-bold text-content-heading">
                      {'\u20B9'}{formatINR(viewingQuote.quoted_price)}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-content-muted">Estimated Time</p>
                    <p className="text-sm font-medium text-content-body">
                      {viewingQuote.estimated_time}
                    </p>
                  </div>
                </div>
                {viewingQuote.provider_notes && (
                  <p className="text-sm text-content-secondary">
                    {viewingQuote.provider_notes}
                  </p>
                )}
              </div>
            )}

            <div className="text-xs text-content-muted">
              Received on {formatDate(viewingQuote.created_at)} at{' '}
              {formatTime(viewingQuote.created_at)}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
