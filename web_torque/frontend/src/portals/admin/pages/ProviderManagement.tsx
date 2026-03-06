import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod/v4'
import { zodResolver } from '@hookform/resolvers/zod'
import { Plus, Eye, Ban, CheckCircle } from 'lucide-react'
import { Card, Button, Badge, Input, Modal, ConfirmModal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import {
  getProviders,
  createProvider,
  updateProviderStatus,
} from '@/services/admin'
import type { AdminProvider, CreateProviderDTO } from '@/services/admin'
import { formatDate } from '@/hooks/useFormatters'

const createProviderSchema = z.object({
  business_name: z.string().min(2, 'Business name is required'),
  email: z.email('Enter a valid email'),
  address: z.string().min(5, 'Address is required'),
  city: z.string().min(2, 'City is required'),
  phone: z.string().regex(/^\d{10}$/, 'Phone must be 10 digits').optional().or(z.literal('')),
})

type CreateProviderFormData = z.infer<typeof createProviderSchema>

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <Eye className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No providers found</h3>
      <p className="text-sm text-content-secondary">
        Adjust your filters or add a new provider.
      </p>
    </div>
  )
}

export default function ProviderManagement() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [limit, setLimit] = useState(10)
  const [statusFilter, setStatusFilter] = useState('')
  const [cityFilter, setCityFilter] = useState('')
  const [showAddModal, setShowAddModal] = useState(false)
  const [confirmAction, setConfirmAction] = useState<{
    providerId: number
    action: 'active' | 'suspended'
    name: string
  } | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['adminProviders', page, limit, statusFilter, cityFilter],
    queryFn: () =>
      getProviders({
        page,
        limit,
        status: statusFilter || undefined,
        city: cityFilter || undefined,
      }),
  })

  const createMut = useMutation({
    mutationFn: (payload: CreateProviderDTO) => createProvider(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminProviders'] })
      setShowAddModal(false)
      form.reset()
    },
  })

  const statusMut = useMutation({
    mutationFn: ({ id, status }: { id: number; status: 'active' | 'suspended' }) =>
      updateProviderStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminProviders'] })
      setConfirmAction(null)
    },
  })

  const form = useForm<CreateProviderFormData>({
    resolver: zodResolver(createProviderSchema),
    defaultValues: {
      business_name: '',
      email: '',
      address: '',
      city: '',
      phone: '',
    },
  })

  const providers = data?.items ?? []
  const totalPages = data?.pages ?? 1

  function getStatusBadge(status: string) {
    switch (status) {
      case 'active':
        return <Badge variant="success">Active</Badge>
      case 'suspended':
        return <Badge variant="error">Suspended</Badge>
      default:
        return <Badge variant="default">Inactive</Badge>
    }
  }

  return (
    <div>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-semibold text-content-heading">Providers</h1>
        <Button size="sm" onClick={() => setShowAddModal(true)}>
          <Plus className="h-4 w-4" /> Add Provider
        </Button>
      </div>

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
                <option value="active">Active</option>
                <option value="suspended">Suspended</option>
                <option value="inactive">Inactive</option>
              </select>
            </div>
            <div className="w-full sm:w-auto sm:min-w-[140px]">
              <label className="block text-xs text-content-secondary mb-1">City</label>
              <input
                type="text"
                placeholder="Filter by city"
                value={cityFilter}
                onChange={(e) => { setCityFilter(e.target.value); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand placeholder:text-content-muted"
              />
            </div>
            <div className="w-full sm:w-auto sm:min-w-[100px]">
              <label className="block text-xs text-content-secondary mb-1">Per page</label>
              <select
                value={limit}
                onChange={(e) => { setLimit(Number(e.target.value)); setPage(1) }}
                className="w-full rounded-md border border-border bg-surface-input text-content-body text-sm px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand"
              >
                <option value={10}>10</option>
                <option value={25}>25</option>
                <option value={50}>50</option>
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
          ) : providers.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">ID</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Business Name</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden sm:table-cell">City</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Rating</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Created</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {providers.map((p: AdminProvider) => (
                  <tr key={p.id} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3 text-content-body">{p.id}</td>
                    <td className="px-4 py-3 text-content-heading font-medium">{p.business_name}</td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">{p.city}</td>
                    <td className="px-4 py-3">{getStatusBadge(p.status)}</td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      {p.rating_score ? `${parseFloat(p.rating_score).toFixed(1)} (${p.review_count})` : '-'}
                    </td>
                    <td className="px-4 py-3 text-content-muted hidden lg:table-cell">{formatDate(p.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        {p.status === 'active' ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              setConfirmAction({
                                providerId: p.id,
                                action: 'suspended',
                                name: p.business_name,
                              })
                            }
                          >
                            <Ban className="h-3.5 w-3.5" /> Suspend
                          </Button>
                        ) : (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              setConfirmAction({
                                providerId: p.id,
                                action: 'active',
                                name: p.business_name,
                              })
                            }
                          >
                            <CheckCircle className="h-3.5 w-3.5" /> Activate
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

      {/* Add Provider Modal */}
      <Modal
        open={showAddModal}
        onClose={() => { setShowAddModal(false); form.reset() }}
        title="Add Provider"
        footer={
          <>
            <Button variant="secondary" onClick={() => { setShowAddModal(false); form.reset() }}>
              Cancel
            </Button>
            <Button
              loading={createMut.isPending}
              onClick={form.handleSubmit((data) => {
                const payload = { ...data, phone: data.phone || undefined };
                createMut.mutate(payload);
              })}
            >
              Create
            </Button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
          <Input
            label="Business Name"
            required
            error={form.formState.errors.business_name?.message}
            {...form.register('business_name')}
          />
          <Input
            label="Email"
            type="email"
            required
            error={form.formState.errors.email?.message}
            {...form.register('email')}
          />
          <Input
            label="Address"
            required
            error={form.formState.errors.address?.message}
            {...form.register('address')}
          />
          <Input
            label="City"
            required
            error={form.formState.errors.city?.message}
            {...form.register('city')}
          />
          <Input
            label="Phone"
            placeholder="10-digit number"
            maxLength={10}
            error={form.formState.errors.phone?.message}
            {...form.register('phone')}
          />
          {createMut.isError && (
            <p className="text-sm text-error">Failed to create provider. Please try again.</p>
          )}
        </form>
      </Modal>

      {/* Confirm Status Change */}
      <ConfirmModal
        open={!!confirmAction}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => {
          if (confirmAction) {
            statusMut.mutate({
              id: confirmAction.providerId,
              status: confirmAction.action,
            })
          }
        }}
        title={confirmAction?.action === 'suspended' ? 'Suspend Provider' : 'Activate Provider'}
        description={
          confirmAction?.action === 'suspended'
            ? `Are you sure you want to suspend "${confirmAction?.name}"? They will not be able to receive new bookings.`
            : `Are you sure you want to activate "${confirmAction?.name}"?`
        }
        confirmLabel={confirmAction?.action === 'suspended' ? 'Suspend' : 'Activate'}
        confirmVariant={confirmAction?.action === 'suspended' ? 'danger' : 'primary'}
        loading={statusMut.isPending}
      />
    </div>
  )
}
