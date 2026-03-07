import { cn } from '@/lib/utils'
import type { SymptomCard as SymptomCardType } from '@/services/agent'

const URGENCY_STYLES = {
  high: {
    bg: 'bg-red-50 dark:bg-red-950/30',
    border: 'border-red-200 dark:border-red-800',
    dot: 'bg-red-500',
    text: 'text-red-700 dark:text-red-400',
    label: 'High',
  },
  medium: {
    bg: 'bg-orange-50 dark:bg-orange-950/30',
    border: 'border-orange-200 dark:border-orange-800',
    dot: 'bg-orange-500',
    text: 'text-orange-700 dark:text-orange-400',
    label: 'Medium',
  },
  low: {
    bg: 'bg-yellow-50 dark:bg-yellow-950/30',
    border: 'border-yellow-200 dark:border-yellow-800',
    dot: 'bg-yellow-500',
    text: 'text-yellow-700 dark:text-yellow-400',
    label: 'Low',
  },
} as const

interface Props {
  card: SymptomCardType
}

export default function SymptomCard({ card }: Props) {
  return (
    <div className="rounded-lg border border-border bg-surface overflow-hidden">
      <div className="px-3 py-2 bg-surface-subtle border-b border-border">
        <h4 className="text-sm font-semibold text-content-heading">{card.title}</h4>
      </div>
      <div className="divide-y divide-border">
        {card.causes.map((cause, i) => {
          const style = URGENCY_STYLES[cause.urgency] || URGENCY_STYLES.low
          return (
            <div key={i} className={cn('px-3 py-2.5', style.bg)}>
              <div className="flex items-start gap-2">
                <span className={cn('mt-1.5 h-2 w-2 rounded-full shrink-0', style.dot)} />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-content-heading">
                      {cause.label}
                    </span>
                    <span className={cn('text-xs font-medium px-1.5 py-0.5 rounded', style.text, style.border, 'border')}>
                      {style.label}
                    </span>
                  </div>
                  {cause.action && (
                    <p className="text-xs text-content-secondary mt-0.5">{cause.action}</p>
                  )}
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
