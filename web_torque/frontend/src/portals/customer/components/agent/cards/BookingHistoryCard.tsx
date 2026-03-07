import type { BookingHistoryCard as BookingHistoryCardType } from '@/services/agent'

interface Props {
  card: BookingHistoryCardType
}

export default function BookingHistoryCard({ card }: Props) {
  return (
    <div className="rounded-lg border border-border bg-surface overflow-hidden">
      <div className="px-3 py-2 bg-surface-subtle border-b border-border">
        <h4 className="text-sm font-semibold text-content-heading">
          Service History
        </h4>
        <p className="text-xs text-content-secondary">{card.vehicle}</p>
      </div>

      {card.history.length === 0 ? (
        <div className="px-3 py-4 text-center">
          <p className="text-sm text-content-secondary">No service history found</p>
        </div>
      ) : (
        <div className="divide-y divide-border">
          {card.history.map((entry, i) => (
            <div key={i} className="px-3 py-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-content-heading">
                    {entry.service}
                  </p>
                  {entry.provider && (
                    <p className="text-xs text-content-secondary">{entry.provider}</p>
                  )}
                </div>
                <div className="text-right shrink-0">
                  <p className="text-xs text-content-secondary">{entry.date}</p>
                  {entry.cost && (
                    <p className="text-xs font-medium text-content-heading">{entry.cost}</p>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
