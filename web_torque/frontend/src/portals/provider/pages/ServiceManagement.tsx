import { useState, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Plus, Wrench, Pencil, ToggleLeft, ToggleRight } from 'lucide-react'
import {
  Card,
  Button,
  Input,
  Select,
  Textarea,
  Badge,
  Skeleton,
  EmptyState,
  Modal,
} from '@/design-system'
import {
  getMyServices,
  updateService,
  createService,
} from '@/services/provider-portal'
import type {
  ProviderServiceItem,
  UpdateServiceDTO,
} from '@/services/provider-portal'

function formatINR(amount: string | number): string {
  const num = typeof amount === 'string' ? parseFloat(amount) : amount
  return num.toLocaleString('en-IN')
}

const serviceSchema = z.object({
  name: z.string().min(2, 'Name must be at least 2 characters'),
  description: z.string().optional(),
  price: z.string().min(1, 'Price is required').regex(/^\d+(\.\d{1,2})?$/, 'Enter a valid price'),
  estimated_duration_minutes: z.coerce
    .number()
    .min(5, 'Minimum 5 minutes')
    .max(1440, 'Maximum 24 hours'),
  vehicle_type: z.enum(['car', 'two_wheeler', 'both']),
  category_id: z.coerce.number().min(1, 'Select a category'),
})

type ServiceForm = z.infer<typeof serviceSchema>

const VEHICLE_TYPE_OPTIONS = [
  { value: 'car', label: 'Car' },
  { value: 'two_wheeler', label: 'Two Wheeler' },
  { value: 'both', label: 'Both' },
]

const CATEGORY_OPTIONS = [
  { value: '1', label: 'General Service' },
  { value: '2', label: 'Oil Change' },
  { value: '3', label: 'Brake Service' },
  { value: '4', label: 'Tyre & Alignment' },
  { value: '5', label: 'Battery' },
  { value: '6', label: 'AC Service' },
  { value: '7', label: 'Body & Paint' },
  { value: '8', label: 'Detailing' },
  { value: '9', label: 'Other' },
]

export default function ServiceManagement() {
  const queryClient = useQueryClient()
  const [editingService, setEditingService] = useState<ProviderServiceItem | null>(null)
  const [showAddModal, setShowAddModal] = useState(false)

  const servicesQuery = useQuery<ProviderServiceItem[]>({
    queryKey: ['provider', 'services'],
    queryFn: getMyServices,
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: UpdateServiceDTO }) =>
      updateService(id, payload),
    onSuccess: () => {
      setEditingService(null)
      queryClient.invalidateQueries({ queryKey: ['provider', 'services'] })
    },
  })

  const createMutation = useMutation({
    mutationFn: (payload: ServiceForm) =>
      createService({
        name: payload.name,
        description: payload.description,
        price: payload.price,
        estimated_duration_minutes: payload.estimated_duration_minutes,
        vehicle_type: payload.vehicle_type,
        category_id: payload.category_id,
      }),
    onSuccess: () => {
      setShowAddModal(false)
      addForm.reset()
      queryClient.invalidateQueries({ queryKey: ['provider', 'services'] })
    },
  })

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      updateService(id, { is_active }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['provider', 'services'] })
    },
  })

  const editForm = useForm<ServiceForm>({
    resolver: zodResolver(serviceSchema) as any,
  })

  const addForm = useForm<ServiceForm>({
    resolver: zodResolver(serviceSchema) as any,
    defaultValues: {
      name: '',
      description: '',
      price: '',
      estimated_duration_minutes: 60,
      vehicle_type: 'car',
      category_id: 1,
    },
  })

  const handleEdit = useCallback(
    (service: ProviderServiceItem) => {
      setEditingService(service)
      editForm.reset({
        name: service.name,
        description: service.description ?? '',
        price: service.price,
        estimated_duration_minutes: service.estimated_duration_minutes,
        vehicle_type: service.vehicle_type,
        category_id: service.category_id,
      })
    },
    [editForm],
  )

  const handleEditSubmit = useCallback(
    (values: ServiceForm) => {
      if (!editingService) return
      updateMutation.mutate({
        id: editingService.id,
        payload: {
          name: values.name,
          description: values.description,
          price: values.price,
          estimated_duration_minutes: values.estimated_duration_minutes,
          vehicle_type: values.vehicle_type,
        },
      })
    },
    [editingService, updateMutation],
  )

  const handleAddSubmit = useCallback(
    (values: ServiceForm) => {
      createMutation.mutate(values)
    },
    [createMutation],
  )

  const services = servicesQuery.data ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-content-heading">Services</h1>
          <p className="text-sm text-content-secondary mt-1">
            Manage your service catalog and pricing
          </p>
        </div>
        <Button onClick={() => setShowAddModal(true)} className="self-start sm:self-auto">
          <Plus className="h-4 w-4" />
          Add Service
        </Button>
      </div>

      {servicesQuery.isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Skeleton key={i} variant="card" className="h-48" />
          ))}
        </div>
      ) : !services.length ? (
        <Card>
          <EmptyState
            icon={<Wrench className="h-7 w-7 text-content-muted" />}
            title="No services listed"
            description="Add services to your catalog so customers can book with you."
            action={{ label: 'Add Service', onClick: () => setShowAddModal(true) }}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {services.map((service) => (
            <Card key={service.id} className="flex flex-col">
              <Card.Body className="flex-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="text-base font-semibold text-content-heading truncate">
                      {service.name}
                    </h3>
                    <p className="text-xs text-content-muted mt-0.5">
                      {service.category?.name ?? 'General'}
                    </p>
                  </div>
                  <Badge variant={service.is_active ? 'success' : 'default'}>
                    {service.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </div>

                {service.description && (
                  <p className="text-sm text-content-secondary mt-2 line-clamp-2">
                    {service.description}
                  </p>
                )}

                <div className="mt-4 flex items-center gap-4">
                  <div>
                    <p className="text-xs text-content-muted">Price</p>
                    <p className="text-lg font-bold text-content-heading">
                      {'\u20B9'}{formatINR(service.price)}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-content-muted">Duration</p>
                    <p className="text-sm font-medium text-content-body">
                      {service.estimated_duration_minutes} min
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-content-muted">Vehicle</p>
                    <p className="text-sm font-medium text-content-body capitalize">
                      {service.vehicle_type.replace('_', ' ')}
                    </p>
                  </div>
                </div>
              </Card.Body>

              <Card.Footer className="flex items-center justify-between">
                <button
                  type="button"
                  onClick={() =>
                    toggleMutation.mutate({
                      id: service.id,
                      is_active: !service.is_active,
                    })
                  }
                  className="flex items-center gap-1.5 text-sm text-content-secondary hover:text-content-body transition-colors duration-150"
                  aria-label={service.is_active ? 'Deactivate service' : 'Activate service'}
                >
                  {service.is_active ? (
                    <>
                      <ToggleRight className="h-5 w-5 text-success" />
                      On
                    </>
                  ) : (
                    <>
                      <ToggleLeft className="h-5 w-5 text-content-muted" />
                      Off
                    </>
                  )}
                </button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => handleEdit(service)}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  Edit
                </Button>
              </Card.Footer>
            </Card>
          ))}
        </div>
      )}

      {/* Edit Service Modal */}
      <Modal
        open={editingService !== null}
        onClose={() => setEditingService(null)}
        title="Edit Service"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => setEditingService(null)}
              disabled={updateMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={editForm.handleSubmit(handleEditSubmit)}
              loading={updateMutation.isPending}
            >
              Save Changes
            </Button>
          </>
        }
      >
        <form
          onSubmit={editForm.handleSubmit(handleEditSubmit)}
          className="space-y-4"
        >
          <Input
            label="Service Name"
            required
            error={editForm.formState.errors.name?.message}
            {...editForm.register('name')}
          />
          <Textarea
            label="Description"
            placeholder="Describe the service..."
            error={editForm.formState.errors.description?.message}
            {...editForm.register('description')}
          />
          <div className="grid grid-cols-2 gap-4">
            <Input
              label="Price (INR)"
              required
              placeholder="e.g., 500"
              error={editForm.formState.errors.price?.message}
              {...editForm.register('price')}
            />
            <Input
              label="Duration (minutes)"
              required
              type="number"
              error={editForm.formState.errors.estimated_duration_minutes?.message}
              {...editForm.register('estimated_duration_minutes', { valueAsNumber: true })}
            />
          </div>
          <Select
            label="Vehicle Type"
            required
            options={VEHICLE_TYPE_OPTIONS}
            error={editForm.formState.errors.vehicle_type?.message}
            {...editForm.register('vehicle_type')}
          />
          {updateMutation.isError && (
            <p className="text-sm text-error">
              Failed to update service. Please try again.
            </p>
          )}
        </form>
      </Modal>

      {/* Add Service Modal */}
      <Modal
        open={showAddModal}
        onClose={() => {
          setShowAddModal(false)
          addForm.reset()
        }}
        title="Add New Service"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setShowAddModal(false)
                addForm.reset()
              }}
              disabled={createMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={addForm.handleSubmit(handleAddSubmit)}
              loading={createMutation.isPending}
            >
              Add Service
            </Button>
          </>
        }
      >
        <form
          onSubmit={addForm.handleSubmit(handleAddSubmit)}
          className="space-y-4"
        >
          <Input
            label="Service Name"
            required
            placeholder="e.g., Full Car Service"
            error={addForm.formState.errors.name?.message}
            {...addForm.register('name')}
          />
          <Textarea
            label="Description"
            placeholder="Describe the service..."
            error={addForm.formState.errors.description?.message}
            {...addForm.register('description')}
          />
          <Select
            label="Category"
            required
            options={CATEGORY_OPTIONS}
            error={addForm.formState.errors.category_id?.message}
            {...addForm.register('category_id')}
          />
          <div className="grid grid-cols-2 gap-4">
            <Input
              label="Base Price (INR)"
              required
              placeholder="e.g., 1500"
              error={addForm.formState.errors.price?.message}
              {...addForm.register('price')}
            />
            <Input
              label="Duration (minutes)"
              required
              type="number"
              placeholder="e.g., 60"
              error={addForm.formState.errors.estimated_duration_minutes?.message}
              {...addForm.register('estimated_duration_minutes', { valueAsNumber: true })}
            />
          </div>
          <Select
            label="Vehicle Type"
            required
            options={VEHICLE_TYPE_OPTIONS}
            error={addForm.formState.errors.vehicle_type?.message}
            {...addForm.register('vehicle_type')}
          />
          {createMutation.isError && (
            <p className="text-sm text-error">
              Failed to create service. Please try again.
            </p>
          )}
        </form>
      </Modal>
    </div>
  )
}
