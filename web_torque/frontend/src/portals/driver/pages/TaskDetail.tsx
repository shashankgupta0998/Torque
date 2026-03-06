import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, MapPin, Clock, Car, Phone, MessageSquare } from 'lucide-react'
import { Card, Button, StatusBadge, ConfirmModal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getMyTasks, updateTaskStatus } from '@/services/driver'
import type { DriverTask, DriverTaskStatus } from '@/services/driver'
import { formatDateTime } from '@/hooks/useFormatters'
import { cn } from '@/lib/utils'

const STATUS_STEPS: { status: DriverTaskStatus; label: string }[] = [
  { status: 'assigned', label: 'Assigned' },
  { status: 'en_route_to_customer', label: 'En Route to Customer' },
  { status: 'vehicle_picked_up', label: 'Vehicle Picked Up' },
  { status: 'delivered_to_garage', label: 'Delivered to Garage' },
  { status: 'en_route_return', label: 'En Route Return' },
  { status: 'returned_to_customer', label: 'Returned to Customer' },
]

function getNextAction(status: DriverTaskStatus): { label: string; nextStatus: DriverTaskStatus } | null {
  switch (status) {
    case 'assigned':
      return { label: 'Start Pickup', nextStatus: 'en_route_to_customer' }
    case 'en_route_to_customer':
      return { label: 'Mark Vehicle Picked Up', nextStatus: 'vehicle_picked_up' }
    case 'vehicle_picked_up':
      return { label: 'Mark Delivered to Garage', nextStatus: 'delivered_to_garage' }
    case 'delivered_to_garage':
      return null
    case 'en_route_return':
      return { label: 'Mark Returned to Customer', nextStatus: 'returned_to_customer' }
    default:
      return null
  }
}

function StatusStepper({ currentStatus }: { currentStatus: DriverTaskStatus }) {
  const currentIndex = STATUS_STEPS.findIndex((s) => s.status === currentStatus)

  return (
    <div className="space-y-0">
      {STATUS_STEPS.map((step, index) => {
        const isCompleted = index < currentIndex
        const isCurrent = index === currentIndex
        const isFuture = index > currentIndex

        return (
          <div key={step.status} className="flex items-start gap-3">
            {/* Circle + Line */}
            <div className="flex flex-col items-center">
              <div
                className={cn(
                  'h-6 w-6 rounded-full flex items-center justify-center shrink-0 text-xs font-medium',
                  isCompleted && 'bg-success text-content-inverse',
                  isCurrent && 'bg-brand text-content-inverse',
                  isFuture && 'bg-surface-subtle text-content-muted border border-border'
                )}
              >
                {isCompleted ? '\u2713' : index + 1}
              </div>
              {index < STATUS_STEPS.length - 1 && (
                <div
                  className={cn(
                    'w-0.5 h-6',
                    isCompleted ? 'bg-success' : 'bg-border'
                  )}
                />
              )}
            </div>

            {/* Label */}
            <div className="pt-0.5">
              <p
                className={cn(
                  'text-sm',
                  isCompleted && 'text-content-secondary',
                  isCurrent && 'text-content-heading font-medium',
                  isFuture && 'text-content-muted'
                )}
              >
                {step.label}
              </p>
            </div>
          </div>
        )
      })}
    </div>
  )
}

export default function TaskDetail() {
  const { taskId } = useParams<{ taskId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [confirmAction, setConfirmAction] = useState<{
    label: string
    nextStatus: string
  } | null>(null)
  const [showPhone, setShowPhone] = useState(false)

  const { data: tasks, isLoading } = useQuery({
    queryKey: ['driverTasks'],
    queryFn: getMyTasks,
  })

  const task: DriverTask | undefined = tasks?.find(
    (t) => t.id === Number(taskId)
  )

  const mutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      updateTaskStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['driverTasks'] })
      setConfirmAction(null)
    },
  })

  if (isLoading) {
    return (
      <div>
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="flex items-center gap-1 text-sm text-content-secondary hover:text-content-heading transition-colors duration-150 mb-4"
        >
          <ArrowLeft className="h-4 w-4" /> Back
        </button>
        <SkeletonList count={2} variant="card" />
      </div>
    )
  }

  if (!task) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-center">
        <h3 className="text-base font-medium text-content-heading mb-1">Task not found</h3>
        <p className="text-sm text-content-secondary mb-4">
          This task may not exist or you may not have access to it.
        </p>
        <Button variant="secondary" size="sm" onClick={() => navigate('/driver/tasks')}>
          Back to Tasks
        </Button>
      </div>
    )
  }

  const action = getNextAction(task.status)

  return (
    <div>
      <button
        type="button"
        onClick={() => navigate(-1)}
        className="flex items-center gap-1 text-sm text-content-secondary hover:text-content-heading transition-colors duration-150 mb-4"
      >
        <ArrowLeft className="h-4 w-4" /> Back
      </button>

      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-semibold text-content-heading">
          Task #{task.id}
        </h1>
        <StatusBadge status={task.status} />
      </div>

      {/* Booking Info */}
      <Card className="mb-4">
        <Card.Header>
          <h2 className="text-sm font-semibold text-content-heading">
            Booking #{task.booking_id}
          </h2>
        </Card.Header>
        <Card.Body>
          <div className="space-y-3">
            {task.booking?.vehicle && (
              <div className="flex items-center gap-2 text-sm text-content-body">
                <Car className="h-4 w-4 shrink-0 text-content-muted" />
                <span>
                  {task.booking.vehicle.make} {task.booking.vehicle.model} -{' '}
                  {task.booking.vehicle.registration_number}
                </span>
              </div>
            )}

            {task.pickup_address && (
              <div className="flex items-start gap-2 text-sm text-content-body">
                <MapPin className="h-4 w-4 shrink-0 mt-0.5 text-content-muted" />
                <div>
                  <p className="text-xs text-content-muted mb-0.5">Pickup Location</p>
                  <p>{task.pickup_address}</p>
                </div>
              </div>
            )}

            {task.drop_address && (
              <div className="flex items-start gap-2 text-sm text-content-body">
                <MapPin className="h-4 w-4 shrink-0 mt-0.5 text-content-muted" />
                <div>
                  <p className="text-xs text-content-muted mb-0.5">Drop-off Location</p>
                  <p>{task.drop_address}</p>
                </div>
              </div>
            )}

            <div className="flex items-center gap-2 text-sm text-content-body">
              <Clock className="h-4 w-4 shrink-0 text-content-muted" />
              <div>
                <p className="text-xs text-content-muted mb-0.5">Assigned</p>
                <p>{formatDateTime(task.assigned_at)}</p>
              </div>
            </div>

            {task.started_at && (
              <div className="flex items-center gap-2 text-sm text-content-body">
                <Clock className="h-4 w-4 shrink-0 text-content-muted" />
                <div>
                  <p className="text-xs text-content-muted mb-0.5">Started</p>
                  <p>{formatDateTime(task.started_at)}</p>
                </div>
              </div>
            )}

            {task.completed_at && (
              <div className="flex items-center gap-2 text-sm text-content-body">
                <Clock className="h-4 w-4 shrink-0 text-content-muted" />
                <div>
                  <p className="text-xs text-content-muted mb-0.5">Completed</p>
                  <p>{formatDateTime(task.completed_at)}</p>
                </div>
              </div>
            )}
          </div>
        </Card.Body>
      </Card>

      {/* Status Stepper */}
      <Card className="mb-4">
        <Card.Header>
          <h2 className="text-sm font-semibold text-content-heading">Progress</h2>
        </Card.Header>
        <Card.Body>
          <StatusStepper currentStatus={task.status} />
        </Card.Body>
      </Card>

      {/* Contact Customer */}
      <Card className="mb-4">
        <Card.Body>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Phone className="h-4 w-4 text-content-muted" />
              <span className="text-sm text-content-body">Contact Customer</span>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowPhone(!showPhone)}
            >
              {showPhone ? 'Hide' : 'Show'} Phone
            </Button>
          </div>
          {showPhone && (
            <p className="mt-2 text-sm text-content-heading font-medium">
              Phone number will be provided by the dispatch system.
            </p>
          )}
        </Card.Body>
      </Card>

      {/* Notes */}
      <Card className="mb-4">
        <Card.Header>
          <h2 className="text-sm font-semibold text-content-heading flex items-center gap-2">
            <MessageSquare className="h-4 w-4" /> Notes
          </h2>
        </Card.Header>
        <Card.Body>
          <p className="text-sm text-content-muted">
            No notes added yet. Notes from the dispatch system will appear here.
          </p>
        </Card.Body>
      </Card>

      {/* Action Button */}
      {action && (
        <div className="sticky bottom-16 py-3">
          <Button
            size="lg"
            className="w-full"
            onClick={() => setConfirmAction({ label: action.label, nextStatus: action.nextStatus })}
          >
            {action.label}
          </Button>
        </div>
      )}

      {/* Confirmation Modal */}
      <ConfirmModal
        open={!!confirmAction}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => {
          if (confirmAction && task) {
            mutation.mutate({
              id: task.id,
              status: confirmAction.nextStatus,
            })
          }
        }}
        title="Confirm Status Update"
        description={`Are you sure you want to "${confirmAction?.label}"? This action will update the task status.`}
        confirmLabel={confirmAction?.label ?? 'Confirm'}
        loading={mutation.isPending}
      />
    </div>
  )
}
