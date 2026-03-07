import { cn } from '@/lib/utils'
import type { VehicleHealthCard as VehicleHealthCardType } from '@/services/agent'

const STATUS_STYLES = {
  overdue: {
    bg: 'bg-red-100 dark:bg-red-950/40',
    text: 'text-red-700 dark:text-red-400',
    label: 'Overdue',
  },
  due_soon: {
    bg: 'bg-orange-100 dark:bg-orange-950/40',
    text: 'text-orange-700 dark:text-orange-400',
    label: 'Due Soon',
  },
  ok: {
    bg: 'bg-green-100 dark:bg-green-950/40',
    text: 'text-green-700 dark:text-green-400',
    label: 'OK',
  },
  unknown: {
    bg: 'bg-gray-100 dark:bg-gray-800',
    text: 'text-content-secondary',
    label: 'Unknown',
  },
} as const

interface Props {
  card: VehicleHealthCardType
}

export default function VehicleHealthCard({ card }: Props) {
  return (
    <div className="rounded-lg border border-border bg-surface overflow-hidden">
      <div className="px-3 py-2 bg-surface-subtle border-b border-border">
        <h4 className="text-sm font-semibold text-content-heading">
          {card.vehicle}
        </h4>
        <p className="text-xs text-content-secondary">Service Intervals</p>
      </div>
      <div className="divide-y divide-border">
        {card.intervals.map((interval, i) => {
          const style = STATUS_STYLES[interval.status] || STATUS_STYLES.unknown
          return (
            <div key={i} className="px-3 py-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-medium text-content-heading">
                  {interval.service}
                </p>
                {interval.due_km && (
                  <p className="text-xs text-content-secondary">
                    Due at {interval.due_km.toLocaleString()} km
                  </p>
                )}
                {interval.last_done && (
                  <p className="text-xs text-content-muted">
                    Last done: {interval.last_done}
                  </p>
                )}
              </div>
              <span className={cn('text-xs font-medium px-2 py-0.5 rounded-full', style.bg, style.text)}>
                {style.label}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
