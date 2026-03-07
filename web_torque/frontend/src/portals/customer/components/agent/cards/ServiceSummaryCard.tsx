import { Wrench } from 'lucide-react'
import type { ServiceSummaryCard as ServiceSummaryCardType } from '@/services/agent'

interface Props {
  card: ServiceSummaryCardType
}

export default function ServiceSummaryCard({ card }: Props) {
  return (
    <div className="rounded-lg border border-border bg-surface overflow-hidden">
      <div className="px-3 py-2 bg-surface-subtle border-b border-border flex items-center gap-2">
        <Wrench className="h-4 w-4 text-brand" />
        <h4 className="text-sm font-semibold text-content-heading">
          {card.service_name}
        </h4>
      </div>

      <div className="px-3 py-3 space-y-3">
        <div>
          <p className="text-xs font-medium text-content-secondary uppercase tracking-wide">
            What it involves
          </p>
          <p className="text-sm text-content-body mt-0.5">{card.what_it_involves}</p>
        </div>

        <div>
          <p className="text-xs font-medium text-content-secondary uppercase tracking-wide">
            Why it matters
          </p>
          <p className="text-sm text-content-body mt-0.5">{card.why_it_matters}</p>
        </div>

        {(card.typical_cost || card.frequency) && (
          <div className="flex items-center gap-4 pt-1">
            {card.typical_cost && (
              <div>
                <p className="text-xs text-content-muted">Typical cost</p>
                <p className="text-sm font-medium text-content-heading">{card.typical_cost}</p>
              </div>
            )}
            {card.frequency && (
              <div>
                <p className="text-xs text-content-muted">Frequency</p>
                <p className="text-sm font-medium text-content-heading">{card.frequency}</p>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
