import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Plus, MessageSquare, Clock } from 'lucide-react'
import {
  Button,
  Card,
  Input,
  Textarea,
  Select,
  Modal,
  ConfirmModal,
  Badge,
  Skeleton,
  EmptyState,
  FileUpload,
} from '@/design-system'
import {
  getQuoteRequests,
  createQuoteRequest,
  respondToQuote,
  type QuoteRequest,
  type QuoteRequestStatus,
  type QuoteRespondAction,
} from '@/services/quotes'
import { getVehicles } from '@/services/customers'
import { format } from 'date-fns'

function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  return num.toLocaleString('en-IN')
}

const STATUS_BADGE_VARIANT: Record<QuoteRequestStatus, 'default' | 'success' | 'warning' | 'error' | 'info'> = {
  open: 'info',
  responded: 'warning',
  accepted: 'success',
  rejected: 'error',
  expired: 'default',
}

interface CreateQuoteForm {
  provider_id: string
  vehicle_id: string
  description: string
}

export default function QuoteRequests() {
  const queryClient = useQueryClient()
  const [showCreate, setShowCreate] = useState(false)
  const [respondTarget, setRespondTarget] = useState<{ quote: QuoteRequest; action: QuoteRespondAction } | null>(null)
  const [, setPhotos] = useState<File[]>([])

  const { data: quotes, isLoading } = useQuery({
    queryKey: ['quote-requests'],
    queryFn: getQuoteRequests,
  })

  const { data: vehicles } = useQuery({
    queryKey: ['vehicles'],
    queryFn: getVehicles,
  })

  const createForm = useForm<CreateQuoteForm>()

  const createMutation = useMutation({
    mutationFn: (data: CreateQuoteForm) =>
      createQuoteRequest({
        provider_id: parseInt(data.provider_id, 10),
        vehicle_id: parseInt(data.vehicle_id, 10),
        description: data.description,
        photos: [],
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quote-requests'] })
      setShowCreate(false)
      createForm.reset()
      setPhotos([])
    },
  })

  const respondMutation = useMutation({
    mutationFn: ({ id, action }: { id: number; action: QuoteRespondAction }) =>
      respondToQuote(id, action),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quote-requests'] })
      setRespondTarget(null)
    },
  })

  const vehicleOptions = (vehicles ?? []).map((v) => ({
    value: String(v.id),
    label: `${v.make} ${v.model} (${v.registration_number})`,
  }))

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-content-heading">Quote Requests</h1>
        </div>
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="bg-surface border border-border rounded-lg p-4">
              <Skeleton variant="text" lines={3} />
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-content-heading">Quote Requests</h1>
        <Button variant="primary" size="sm" onClick={() => setShowCreate(true)}>
          <Plus className="h-4 w-4 mr-1" />
          New Request
        </Button>
      </div>

      {!quotes?.length ? (
        <EmptyState
          icon={<MessageSquare className="h-7 w-7 text-content-muted" />}
          title="No quote requests"
          description="Request a custom quote from a provider for specific repairs."
          action={{ label: 'Create Request', onClick: () => setShowCreate(true) }}
        />
      ) : (
        <div className="space-y-3">
          {quotes.map((quote) => (
            <Card key={quote.id} className="p-4 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <Badge variant={STATUS_BADGE_VARIANT[quote.status]}>
                      {quote.status.charAt(0).toUpperCase() + quote.status.slice(1)}
                    </Badge>
                    <span className="text-xs text-content-muted">#{quote.id}</span>
                  </div>
                  <p className="text-sm font-medium text-content-heading">
                    {quote.provider?.business_name || `Provider #${quote.provider_id}`}
                  </p>
                  <p className="text-sm text-content-secondary truncate">
                    {quote.description}
                  </p>
                  <p className="text-xs text-content-muted mt-1">
                    {quote.vehicle?.make} {quote.vehicle?.model}
                    {' '}&middot;{' '}
                    {format(new Date(quote.created_at), 'dd MMM yyyy')}
                  </p>
                </div>

                {/* Quoted price */}
                {quote.quoted_price && (
                  <div className="text-right shrink-0">
                    <p className="text-sm font-semibold text-content-heading">
                      &#8377;{formatINR(quote.quoted_price)}
                    </p>
                    {quote.quoted_duration_minutes && (
                      <p className="text-xs text-content-muted flex items-center gap-1 justify-end">
                        <Clock className="h-3 w-3" />
                        ~{quote.quoted_duration_minutes} min
                      </p>
                    )}
                  </div>
                )}
              </div>

              {/* Provider note */}
              {quote.provider_note && (
                <div className="bg-surface-subtle rounded-md p-3">
                  <p className="text-xs text-content-muted mb-1">Provider's Note:</p>
                  <p className="text-sm text-content-body">{quote.provider_note}</p>
                </div>
              )}

              {/* Actions for responded quotes */}
              {quote.status === 'responded' && (
                <div className="flex gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => setRespondTarget({ quote, action: 'accept' })}
                  >
                    Accept Quote
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => setRespondTarget({ quote, action: 'reject' })}
                  >
                    Reject
                  </Button>
                </div>
              )}

              {/* Expiry info */}
              {quote.status === 'open' && (
                <p className="text-xs text-content-muted">
                  Expires: {format(new Date(quote.expires_at), 'dd MMM yyyy, hh:mm a')}
                </p>
              )}
            </Card>
          ))}
        </div>
      )}

      {/* Create Quote Request Modal */}
      <Modal
        open={showCreate}
        onClose={() => {
          setShowCreate(false)
          createForm.reset()
          setPhotos([])
        }}
        title="New Quote Request"
      >
        <form
          onSubmit={createForm.handleSubmit((data) => createMutation.mutate(data))}
          className="space-y-4"
        >
          <Input
            label="Provider ID"
            placeholder="Enter provider ID"
            error={createForm.formState.errors.provider_id?.message}
            {...createForm.register('provider_id', {
              required: 'Provider ID is required',
              pattern: { value: /^\d+$/, message: 'Must be a number' },
            })}
          />

          <Select
            label="Vehicle"
            options={vehicleOptions}
            placeholder="Select vehicle"
            error={createForm.formState.errors.vehicle_id?.message}
            {...createForm.register('vehicle_id', {
              required: 'Vehicle is required',
            })}
          />

          <Textarea
            label="Description"
            placeholder="Describe the issue or service you need..."
            error={createForm.formState.errors.description?.message}
            {...createForm.register('description', {
              required: 'Description is required',
              minLength: { value: 10, message: 'Please provide more detail' },
            })}
          />

          <FileUpload
            label="Photos (optional)"
            accept="image/*"
            maxFiles={5}
            maxSizeMB={5}
            onChange={setPhotos}
          />

          {createMutation.error && (
            <p className="text-sm text-error">
              {(createMutation.error as { message?: string }).message || 'Failed to create request'}
            </p>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <Button
              variant="secondary"
              onClick={() => {
                setShowCreate(false)
                createForm.reset()
              }}
            >
              Cancel
            </Button>
            <Button type="submit" loading={createMutation.isPending}>
              Submit Request
            </Button>
          </div>
        </form>
      </Modal>

      {/* Accept/Reject Confirmation */}
      <ConfirmModal
        open={!!respondTarget}
        onClose={() => setRespondTarget(null)}
        onConfirm={() =>
          respondTarget &&
          respondMutation.mutate({
            id: respondTarget.quote.id,
            action: respondTarget.action,
          })
        }
        title={respondTarget?.action === 'accept' ? 'Accept this quote?' : 'Reject this quote?'}
        description={
          respondTarget?.action === 'accept'
            ? `This will accept the quote of \u20B9${respondTarget.quote.quoted_price ? formatINR(respondTarget.quote.quoted_price) : '0'} from ${respondTarget.quote.provider?.business_name || 'the provider'}.`
            : 'This will reject the provider\'s quote. This action cannot be undone.'
        }
        confirmLabel={respondTarget?.action === 'accept' ? 'Accept' : 'Reject'}
        confirmVariant={respondTarget?.action === 'accept' ? 'primary' : 'danger'}
        loading={respondMutation.isPending}
      />
    </div>
  )
}
