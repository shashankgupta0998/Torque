import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Car, Plus, Trash2, Fuel } from 'lucide-react'
import {
  Button,
  Card,
  Input,
  Select,
  Modal,
  ConfirmModal,
  Skeleton,
  EmptyState,
  Badge,
} from '@/design-system'
import {
  getVehicles,
  addVehicle,
  deleteVehicle,
  type Vehicle,
  type AddVehicleDTO,
} from '@/services/customers'

interface AddVehicleForm {
  registration_number: string
  make: string
  model: string
  year: string
  fuel_type: string
  vehicle_type: string
  terrain_profile: string
  monthly_km_band: string
}

const FUEL_OPTIONS = [
  { value: 'petrol', label: 'Petrol' },
  { value: 'diesel', label: 'Diesel' },
  { value: 'cng', label: 'CNG' },
  { value: 'electric', label: 'Electric' },
  { value: 'hybrid', label: 'Hybrid' },
]

const VEHICLE_TYPE_OPTIONS = [
  { value: 'car', label: '4-Wheeler (Car)' },
  { value: 'two_wheeler', label: '2-Wheeler (Bike/Scooter)' },
]

const TERRAIN_OPTIONS = [
  { value: 'city', label: 'Mostly city' },
  { value: 'highway', label: 'Mostly highway' },
  { value: 'mixed', label: 'Mixed city + highway' },
  { value: 'rough', label: 'Rough / unpaved roads' },
]

const KM_BAND_OPTIONS = [
  { value: 'lt_500', label: 'Under 500 km / month' },
  { value: '500_1500', label: '500–1,500 km / month' },
  { value: '1500_3000', label: '1,500–3,000 km / month' },
  { value: 'gt_3000', label: 'Over 3,000 km / month' },
]

const labelFor = (
  options: { value: string; label: string }[],
  value: string | null,
): string | null => options.find((o) => o.value === value)?.label ?? null

export default function VehicleList() {
  const queryClient = useQueryClient()
  const [showAddModal, setShowAddModal] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Vehicle | null>(null)

  const { data: vehicles, isLoading } = useQuery({
    queryKey: ['vehicles'],
    queryFn: getVehicles,
  })

  const addForm = useForm<AddVehicleForm>({
    defaultValues: {
      fuel_type: 'petrol',
      vehicle_type: 'car',
      terrain_profile: 'mixed',
      monthly_km_band: '500_1500',
    },
  })

  const addMutation = useMutation({
    mutationFn: (data: AddVehicleForm) =>
      addVehicle({
        registration_number: data.registration_number,
        terrain_profile: data.terrain_profile as AddVehicleDTO['terrain_profile'],
        monthly_km_band: data.monthly_km_band as AddVehicleDTO['monthly_km_band'],
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      setShowAddModal(false)
      addForm.reset()
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteVehicle(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      setDeleteTarget(null)
    },
  })

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-content-heading">My Vehicles</h1>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {[1, 2].map((i) => (
            <div key={i} className="bg-surface border border-border rounded-lg p-4">
              <Skeleton variant="text" lines={4} />
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-content-heading">My Vehicles</h1>
        <Button
          variant="primary"
          size="sm"
          onClick={() => setShowAddModal(true)}
        >
          <Plus className="h-4 w-4 mr-1" />
          Add Vehicle
        </Button>
      </div>

      {!vehicles?.length ? (
        <EmptyState
          icon={<Car className="h-7 w-7 text-content-muted" />}
          title="No vehicles yet"
          description="Add your first vehicle to start booking services."
          action={{ label: 'Add Vehicle', onClick: () => setShowAddModal(true) }}
        />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {vehicles.map((vehicle) => (
            <Card key={vehicle.id} className="p-4 space-y-3">
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-3">
                  <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-brand-light shrink-0">
                    <Car className="h-5 w-5 text-brand" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-content-heading">
                      {vehicle.make} {vehicle.model}
                    </p>
                    <p className="text-xs text-content-muted">{vehicle.year}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setDeleteTarget(vehicle)}
                  className="p-1.5 rounded-md text-content-muted hover:text-error hover:bg-error-bg transition-colors duration-150"
                  aria-label={`Delete ${vehicle.make} ${vehicle.model}`}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <Badge variant="info">{vehicle.registration_number}</Badge>
                <Badge variant={vehicle.vehicle_type === 'car' ? 'default' : 'warning'}>
                  {vehicle.vehicle_type === 'car' ? '4W' : '2W'}
                </Badge>
              </div>

              <div className="flex items-center gap-1 text-xs text-content-secondary">
                <Fuel className="h-3.5 w-3.5" />
                <span className="capitalize">{vehicle.fuel_type}</span>
              </div>

              {vehicle.terrain_profile && (
                <div className="text-xs text-content-secondary">
                  {labelFor(TERRAIN_OPTIONS, vehicle.terrain_profile)}
                  {' · '}
                  {labelFor(KM_BAND_OPTIONS, vehicle.monthly_km_band)}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      {/* Add Vehicle Modal */}
      <Modal
        open={showAddModal}
        onClose={() => {
          setShowAddModal(false)
          addForm.reset()
        }}
        title="Add Vehicle"
      >
        <form
          onSubmit={addForm.handleSubmit((data) => addMutation.mutate(data))}
          className="space-y-4"
        >
          <Input
            label="Registration Number"
            placeholder="e.g. KA01AB1234"
            error={addForm.formState.errors.registration_number?.message}
            {...addForm.register('registration_number', {
              required: 'Registration number is required',
              minLength: { value: 4, message: 'Enter a valid registration number' },
            })}
          />
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Make"
              placeholder="e.g. Maruti"
              error={addForm.formState.errors.make?.message}
              {...addForm.register('make', { required: 'Make is required' })}
            />
            <Input
              label="Model"
              placeholder="e.g. Swift"
              error={addForm.formState.errors.model?.message}
              {...addForm.register('model', { required: 'Model is required' })}
            />
          </div>
          <Input
            label="Year"
            placeholder="e.g. 2022"
            maxLength={4}
            error={addForm.formState.errors.year?.message}
            {...addForm.register('year', {
              required: 'Year is required',
              pattern: { value: /^\d{4}$/, message: 'Enter a valid year' },
            })}
          />
          <Select
            label="Fuel Type"
            options={FUEL_OPTIONS}
            {...addForm.register('fuel_type')}
          />
          <Select
            label="Vehicle Type"
            options={VEHICLE_TYPE_OPTIONS}
            {...addForm.register('vehicle_type')}
          />
          <Select
            label="Primary terrain"
            options={TERRAIN_OPTIONS}
            {...addForm.register('terrain_profile')}
          />
          <Select
            label="Monthly distance"
            options={KM_BAND_OPTIONS}
            {...addForm.register('monthly_km_band')}
          />

          {addMutation.error && (
            <p className="text-sm text-error">
              {(addMutation.error as { message?: string }).message || 'Failed to add vehicle'}
            </p>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <Button
              variant="secondary"
              onClick={() => {
                setShowAddModal(false)
                addForm.reset()
              }}
            >
              Cancel
            </Button>
            <Button type="submit" loading={addMutation.isPending}>
              Add Vehicle
            </Button>
          </div>
        </form>
      </Modal>

      {/* Delete Confirmation */}
      <ConfirmModal
        open={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
        title="Delete Vehicle"
        description={
          deleteTarget
            ? `Are you sure you want to remove ${deleteTarget.make} ${deleteTarget.model} (${deleteTarget.registration_number})?`
            : ''
        }
        confirmLabel="Delete"
        confirmVariant="danger"
        loading={deleteMutation.isPending}
      />
    </div>
  )
}
