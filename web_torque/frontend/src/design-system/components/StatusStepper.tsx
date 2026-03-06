import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'

const BOOKING_STEPS = [
  { key: 'pending', label: 'Pending' },
  { key: 'confirmed', label: 'Confirmed' },
  { key: 'in_progress', label: 'In Progress' },
  { key: 'awaiting_approval', label: 'Approval' },
  { key: 'ready', label: 'Ready' },
  { key: 'completed', label: 'Completed' },
] as const

interface StatusStepperProps {
  currentStatus: string
  className?: string
}

export function StatusStepper({ currentStatus, className }: StatusStepperProps) {
  if (currentStatus === 'cancelled') {
    return (
      <div className={cn('flex items-center justify-center py-4', className)}>
        <span className="inline-flex items-center px-4 py-2 rounded-md bg-status-cancelled-bg text-status-cancelled-text text-sm font-medium">
          Booking Cancelled
        </span>
      </div>
    )
  }

  const currentIdx = BOOKING_STEPS.findIndex((s) => s.key === currentStatus)

  return (
    <div className={cn('w-full', className)}>
      <div className="flex items-center justify-between">
        {BOOKING_STEPS.map((step, idx) => {
          const isCompleted = idx < currentIdx
          const isCurrent = idx === currentIdx
          const isPending = idx > currentIdx

          return (
            <div key={step.key} className="flex flex-col items-center flex-1">
              <div className="flex items-center w-full">
                {idx > 0 && (
                  <div
                    className={cn(
                      'flex-1 h-0.5',
                      isCompleted || isCurrent ? 'bg-brand' : 'bg-border',
                    )}
                  />
                )}
                <div
                  className={cn(
                    'flex items-center justify-center rounded-full shrink-0',
                    'h-7 w-7 text-xs font-semibold',
                    'transition-colors duration-150',
                    isCompleted && 'bg-brand text-content-inverse',
                    isCurrent && 'bg-brand text-content-inverse ring-2 ring-brand-muted',
                    isPending && 'bg-surface-subtle text-content-muted border border-border',
                  )}
                >
                  {isCompleted ? <Check className="h-4 w-4" /> : idx + 1}
                </div>
                {idx < BOOKING_STEPS.length - 1 && (
                  <div
                    className={cn(
                      'flex-1 h-0.5',
                      isCompleted ? 'bg-brand' : 'bg-border',
                    )}
                  />
                )}
              </div>
              <span
                className={cn(
                  'mt-1.5 text-xs text-center leading-tight',
                  isCurrent ? 'text-brand font-semibold' : 'text-content-muted',
                )}
              >
                {step.label}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
