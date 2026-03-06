import { cn } from '@/lib/utils'

type BookingStatus =
  | 'pending'
  | 'confirmed'
  | 'in_progress'
  | 'awaiting_approval'
  | 'ready'
  | 'completed'
  | 'cancelled'

interface StatusConfig {
  bg: string
  text: string
  label: string
}

const STATUS_CONFIG: Record<BookingStatus, StatusConfig> = {
  pending: {
    bg: 'bg-status-pending-bg',
    text: 'text-status-pending-text',
    label: 'Pending',
  },
  confirmed: {
    bg: 'bg-status-confirmed-bg',
    text: 'text-status-confirmed-text',
    label: 'Confirmed',
  },
  in_progress: {
    bg: 'bg-status-progress-bg',
    text: 'text-status-progress-text',
    label: 'In Progress',
  },
  awaiting_approval: {
    bg: 'bg-status-awaiting-bg',
    text: 'text-status-awaiting-text',
    label: 'Awaiting Approval',
  },
  ready: {
    bg: 'bg-status-ready-bg',
    text: 'text-status-ready-text',
    label: 'Ready',
  },
  completed: {
    bg: 'bg-status-completed-bg',
    text: 'text-status-completed-text',
    label: 'Completed',
  },
  cancelled: {
    bg: 'bg-status-cancelled-bg',
    text: 'text-status-cancelled-text',
    label: 'Cancelled',
  },
}

interface StatusBadgeProps {
  status: string
  className?: string
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const config = STATUS_CONFIG[status as BookingStatus] ?? {
    bg: 'bg-surface-subtle',
    text: 'text-content-muted',
    label: status,
  }

  return (
    <span
      className={cn(
        'inline-flex items-center px-2 py-0.5 rounded-sm text-xs font-medium',
        config.bg,
        config.text,
        className
      )}
    >
      {config.label}
    </span>
  )
}
