import { cn } from '@/lib/utils'
import { AlertTriangle, AlertCircle, Info } from 'lucide-react'
import type { WarningLightCard as WarningLightCardType } from '@/services/agent'

const URGENCY_CONFIG = {
  high: {
    icon: AlertTriangle,
    containerBg: 'bg-red-50 dark:bg-red-950/30',
    iconColor: 'text-red-500',
    borderColor: 'border-red-200 dark:border-red-800',
  },
  medium: {
    icon: AlertCircle,
    containerBg: 'bg-yellow-50 dark:bg-yellow-950/30',
    iconColor: 'text-yellow-500',
    borderColor: 'border-yellow-200 dark:border-yellow-800',
  },
  low: {
    icon: Info,
    containerBg: 'bg-blue-50 dark:bg-blue-950/30',
    iconColor: 'text-blue-500',
    borderColor: 'border-blue-200 dark:border-blue-800',
  },
} as const

interface Props {
  card: WarningLightCardType
}

export default function WarningLightCard({ card }: Props) {
  const config = URGENCY_CONFIG[card.urgency] || URGENCY_CONFIG.medium
  const Icon = config.icon

  return (
    <div className={cn('rounded-lg border overflow-hidden', config.containerBg, config.borderColor)}>
      <div className="px-3 py-3">
        <div className="flex items-start gap-3">
          <div className={cn('p-2 rounded-full bg-surface/80 shrink-0', config.iconColor)}>
            <Icon className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <h4 className="text-sm font-semibold text-content-heading">
              {card.light_name}
            </h4>
            <p className="text-xs text-content-body mt-1">
              {card.what_it_means}
            </p>
          </div>
        </div>

        {card.immediate_action && (
          <div className="mt-2.5 px-3 py-2 rounded-md bg-surface/60 border border-border/50">
            <p className="text-xs font-medium text-content-heading">What to do:</p>
            <p className="text-xs text-content-body mt-0.5">{card.immediate_action}</p>
          </div>
        )}

        {card.can_drive !== undefined && (
          <div className="mt-2 flex items-center gap-1.5">
            <span className={cn(
              'h-2 w-2 rounded-full',
              card.can_drive ? 'bg-green-500' : 'bg-red-500',
            )} />
            <span className="text-xs text-content-secondary">
              {card.can_drive
                ? card.drive_note || 'Safe to drive short distances'
                : 'Do not drive — seek immediate assistance'}
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
