import { useState, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Plus, Users, ShieldCheck, ShieldAlert, ShieldX } from 'lucide-react'
import {
  Card,
  Button,
  Input,
  Badge,
  Skeleton,
  EmptyState,
  Modal,
  ConfirmModal,
} from '@/design-system'
import {
  getMyDrivers,
  addDriver,
  toggleDriverStatus,
} from '@/services/provider-portal'
import type { Driver, AddDriverDTO } from '@/services/provider-portal'

const addDriverSchema = z.object({
  full_name: z.string().min(2, 'Name must be at least 2 characters'),
  phone: z
    .string()
    .min(10, 'Phone must be at least 10 digits')
    .max(15, 'Phone must be at most 15 digits')
    .regex(/^[0-9+\-\s]+$/, 'Invalid phone number'),
  password: z
    .string()
    .min(8, 'Password must be at least 8 characters'),
})

type AddDriverForm = z.infer<typeof addDriverSchema>

function KycBadge({ status }: { status: string }) {
  switch (status) {
    case 'cleared':
      return (
        <Badge variant="success">
          <ShieldCheck className="h-3 w-3 mr-1" />
          Cleared
        </Badge>
      )
    case 'verified':
    case 'aadhaar_verified':
      return (
        <Badge variant="info">
          <ShieldAlert className="h-3 w-3 mr-1" />
          Partial
        </Badge>
      )
    case 'rejected':
      return (
        <Badge variant="error">
          <ShieldX className="h-3 w-3 mr-1" />
          Rejected
        </Badge>
      )
    default:
      return (
        <Badge variant="warning">
          <ShieldAlert className="h-3 w-3 mr-1" />
          Pending
        </Badge>
      )
  }
}

export default function DriverManagement() {
  const queryClient = useQueryClient()
  const [showAddModal, setShowAddModal] = useState(false)
  const [toggleTarget, setToggleTarget] = useState<Driver | null>(null)

  const driversQuery = useQuery<Driver[]>({
    queryKey: ['provider', 'drivers'],
    queryFn: getMyDrivers,
  })

  const addMutation = useMutation({
    mutationFn: (payload: AddDriverDTO) => addDriver(payload),
    onSuccess: () => {
      setShowAddModal(false)
      form.reset()
      queryClient.invalidateQueries({ queryKey: ['provider', 'drivers'] })
    },
  })

  const toggleMutation = useMutation({
    mutationFn: (id: number) => toggleDriverStatus(id),
    onSuccess: () => {
      setToggleTarget(null)
      queryClient.invalidateQueries({ queryKey: ['provider', 'drivers'] })
    },
  })

  const form = useForm<AddDriverForm>({
    resolver: zodResolver(addDriverSchema),
    defaultValues: { full_name: '', phone: '', password: '' },
  })

  const handleAddSubmit = useCallback(
    (values: AddDriverForm) => {
      addMutation.mutate(values)
    },
    [addMutation],
  )

  const drivers = driversQuery.data ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-content-heading">Drivers</h1>
          <p className="text-sm text-content-secondary mt-1">
            Manage your pickup and delivery drivers
          </p>
        </div>
        <Button onClick={() => setShowAddModal(true)} className="self-start sm:self-auto">
          <Plus className="h-4 w-4" />
          Add Driver
        </Button>
      </div>

      {driversQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} variant="table-row" />
          ))}
        </div>
      ) : !drivers.length ? (
        <Card>
          <EmptyState
            icon={<Users className="h-7 w-7 text-content-muted" />}
            title="No drivers yet"
            description="Add your first driver to enable vehicle pickup and delivery."
            action={{ label: 'Add Driver', onClick: () => setShowAddModal(true) }}
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-subtle">
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Name
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden sm:table-cell">
                    Phone
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden md:table-cell">
                    KYC Status
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary hidden md:table-cell">
                    Active Tasks
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-content-secondary">
                    Status
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-content-secondary">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {drivers.map((driver) => (
                  <tr
                    key={driver.id}
                    className="hover:bg-surface-subtle transition-colors duration-150"
                  >
                    <td className="px-4 py-3 font-medium text-content-heading">
                      {driver.full_name}
                    </td>
                    <td className="px-4 py-3 text-content-body hidden sm:table-cell">
                      {driver.phone}
                    </td>
                    <td className="px-4 py-3 hidden md:table-cell">
                      <KycBadge status={driver.kyc_overall_status} />
                    </td>
                    <td className="px-4 py-3 text-content-body hidden md:table-cell">
                      {driver.assigned_tasks_count}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        variant={driver.status === 'active' ? 'success' : 'error'}
                      >
                        {driver.status === 'active' ? 'Active' : 'Inactive'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Button
                        size="sm"
                        variant={driver.status === 'active' ? 'secondary' : 'primary'}
                        onClick={() => setToggleTarget(driver)}
                      >
                        {driver.status === 'active' ? 'Disable' : 'Enable'}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Add Driver Modal */}
      <Modal
        open={showAddModal}
        onClose={() => {
          setShowAddModal(false)
          form.reset()
        }}
        title="Add New Driver"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setShowAddModal(false)
                form.reset()
              }}
              disabled={addMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={form.handleSubmit(handleAddSubmit)}
              loading={addMutation.isPending}
            >
              Add Driver
            </Button>
          </>
        }
      >
        <form
          onSubmit={form.handleSubmit(handleAddSubmit)}
          className="space-y-4"
        >
          <Input
            label="Full Name"
            required
            placeholder="Enter driver's full name"
            error={form.formState.errors.full_name?.message}
            {...form.register('full_name')}
          />
          <Input
            label="Phone Number"
            required
            placeholder="e.g., 9876543210"
            error={form.formState.errors.phone?.message}
            {...form.register('phone')}
          />
          <Input
            label="Temporary Password"
            required
            type="password"
            placeholder="Min. 8 characters"
            error={form.formState.errors.password?.message}
            {...form.register('password')}
          />
          {addMutation.isError && (
            <p className="text-sm text-error">
              Failed to add driver. Please check the details and try again.
            </p>
          )}
        </form>
      </Modal>

      {/* Toggle Status Confirmation */}
      <ConfirmModal
        open={toggleTarget !== null}
        onClose={() => setToggleTarget(null)}
        onConfirm={() => {
          if (toggleTarget) {
            toggleMutation.mutate(toggleTarget.id)
          }
        }}
        title={
          toggleTarget?.status === 'active'
            ? 'Disable Driver'
            : 'Enable Driver'
        }
        description={
          toggleTarget?.status === 'active'
            ? `Are you sure you want to disable ${toggleTarget.full_name}? They will no longer be able to accept tasks.`
            : `Re-enable ${toggleTarget?.full_name} to allow them to accept tasks again.`
        }
        confirmLabel={
          toggleTarget?.status === 'active' ? 'Disable' : 'Enable'
        }
        confirmVariant={
          toggleTarget?.status === 'active' ? 'danger' : 'primary'
        }
        loading={toggleMutation.isPending}
      />
    </div>
  )
}
