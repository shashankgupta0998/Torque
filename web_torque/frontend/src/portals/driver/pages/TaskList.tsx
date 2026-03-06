import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { MapPin, Clock, Car, ChevronRight } from 'lucide-react'
import { Card, Button, StatusBadge, ConfirmModal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getMyTasks, updateTaskStatus } from '@/services/driver'
import type { DriverTask, DriverTaskStatus } from '@/services/driver'
import { formatDateTime } from '@/hooks/useFormatters'
import { cn } from '@/lib/utils'

const ACTIVE_STATUSES: DriverTaskStatus[] = [
  'assigned',
  'en_route_to_customer',
  'vehicle_picked_up',
  'delivered_to_garage',
  'en_route_return',
]

const COMPLETED_STATUSES: DriverTaskStatus[] = ['returned_to_customer']

type TabId = 'active' | 'completed'

function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <ClipboardListIcon className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">{title}</h3>
      <p className="text-sm text-content-secondary max-w-xs">{description}</p>
    </div>
  )
}

function ClipboardListIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect width="8" height="4" x="8" y="2" rx="1" ry="1" />
      <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />
      <path d="M12 11h4" /><path d="M12 16h4" />
      <path d="M8 11h.01" /><path d="M8 16h.01" />
    </svg>
  )
}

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

function TaskCard({ task, onAction }: { task: DriverTask; onAction: (taskId: number, nextStatus: string) => void }) {
  const navigate = useNavigate()
  const action = getNextAction(task.status)

  return (
    <Card className="overflow-hidden">
      <Card.Body>
        <div className="flex items-start justify-between mb-3">
          <div>
            <p className="text-sm font-medium text-content-heading">
              Booking #{task.booking_id}
            </p>
            <StatusBadge status={task.status} className="mt-1" />
          </div>
          <button
            type="button"
            onClick={() => navigate(`/driver/tasks/${task.id}`)}
            className="p-1 rounded-md text-content-muted hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
            aria-label="View task details"
          >
            <ChevronRight className="h-5 w-5" />
          </button>
        </div>

        {task.booking?.vehicle && (
          <div className="flex items-center gap-2 text-sm text-content-secondary mb-2">
            <Car className="h-4 w-4 shrink-0" />
            <span>
              {task.booking.vehicle.make} {task.booking.vehicle.model} - {task.booking.vehicle.registration_number}
            </span>
          </div>
        )}

        {task.pickup_address && (
          <div className="flex items-start gap-2 text-sm text-content-secondary mb-2">
            <MapPin className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{task.pickup_address}</span>
          </div>
        )}

        <div className="flex items-center gap-2 text-sm text-content-muted">
          <Clock className="h-4 w-4 shrink-0" />
          <span>{formatDateTime(task.assigned_at)}</span>
        </div>

        {action && (
          <div className="mt-3 pt-3 border-t border-border">
            <Button
              size="sm"
              onClick={() => onAction(task.id, action.nextStatus)}
              className="w-full"
            >
              {action.label}
            </Button>
          </div>
        )}
      </Card.Body>
    </Card>
  )
}

export default function TaskList() {
  const [activeTab, setActiveTab] = useState<TabId>('active')
  const [confirmAction, setConfirmAction] = useState<{
    taskId: number
    nextStatus: string
    label: string
  } | null>(null)

  const queryClient = useQueryClient()

  const { data: tasks, isLoading } = useQuery({
    queryKey: ['driverTasks'],
    queryFn: getMyTasks,
  })

  const mutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      updateTaskStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['driverTasks'] })
      setConfirmAction(null)
    },
  })

  const activeTasks = (tasks ?? []).filter((t) =>
    ACTIVE_STATUSES.includes(t.status)
  )
  const completedTasks = (tasks ?? []).filter((t) =>
    COMPLETED_STATUSES.includes(t.status)
  )

  const displayedTasks = activeTab === 'active' ? activeTasks : completedTasks

  function handleAction(taskId: number, nextStatus: string) {
    const task = tasks?.find((t) => t.id === taskId)
    const action = task ? getNextAction(task.status) : null
    setConfirmAction({
      taskId,
      nextStatus,
      label: action?.label ?? 'Update Status',
    })
  }

  return (
    <div>
      <h1 className="text-xl font-semibold text-content-heading mb-4">My Tasks</h1>

      {/* Tab bar */}
      <div className="flex border-b border-border mb-4">
        {(['active', 'completed'] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setActiveTab(tab)}
            className={cn(
              'flex-1 py-2.5 text-sm font-medium text-center transition-colors duration-150',
              'border-b-2',
              activeTab === tab
                ? 'border-brand text-brand'
                : 'border-transparent text-content-muted hover:text-content-secondary'
            )}
          >
            {tab === 'active' ? 'Active' : 'Completed'}
            <span className="ml-1 text-xs">
              ({tab === 'active' ? activeTasks.length : completedTasks.length})
            </span>
          </button>
        ))}
      </div>

      {/* Content */}
      {isLoading ? (
        <SkeletonList count={3} variant="card" />
      ) : displayedTasks.length === 0 ? (
        <EmptyState
          title={activeTab === 'active' ? 'No active tasks' : 'No completed tasks'}
          description={
            activeTab === 'active'
              ? 'You have no tasks assigned right now. Check back later.'
              : 'Your completed tasks will appear here.'
          }
        />
      ) : (
        <div className="space-y-3">
          {displayedTasks.map((task) => (
            <TaskCard key={task.id} task={task} onAction={handleAction} />
          ))}
        </div>
      )}

      {/* Confirmation Modal */}
      <ConfirmModal
        open={!!confirmAction}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => {
          if (confirmAction) {
            mutation.mutate({
              id: confirmAction.taskId,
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
