import { useQuery } from '@tanstack/react-query'
import { Wrench } from 'lucide-react'
import { Badge, Skeleton, EmptyState } from '@/design-system'
import {
  getMaintenancePanel,
  type MaintenanceInsight,
  type MaintenanceStatus,
  type VehicleMaintenance,
} from '@/services/customers'

/**
 * Maintenance panel — MOD-026 (#21).
 *
 * Shows each vehicle's precomputed maintenance insights. `not_needed` items
 * ("you can skip this") are rendered with the SAME card treatment as `due`
 * items — first-class, never hidden or secondary. This is the anti-upsell
 * mission made visible.
 */

const STATUS_META: Record<
  MaintenanceStatus,
  { variant: 'default' | 'success' | 'warning' | 'error'; label: string; rank: number }
> = {
  // `due` and `not_needed` share rank 0 — equal prominence (AC2).
  due: { variant: 'error', label: 'Due now', rank: 0 },
  not_needed: {
    variant: 'success',
    label: 'Not needed — you can skip this',
    rank: 0,
  },
  due_soon: { variant: 'warning', label: 'Coming up', rank: 1 },
  not_due: { variant: 'default', label: 'Not due', rank: 2 },
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function sortInsights(insights: MaintenanceInsight[]): MaintenanceInsight[] {
  return [...insights].sort(
    (a, b) => STATUS_META[a.status].rank - STATUS_META[b.status].rank,
  )
}

function InsightCard({ insight }: { insight: MaintenanceInsight }) {
  const meta = STATUS_META[insight.status]
  return (
    <div className="bg-surface border border-border rounded-lg p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-base font-semibold text-content-heading">
          {insight.task_label}
        </h3>
        <Badge variant={meta.variant}>{meta.label}</Badge>
      </div>
      <p className="text-sm text-content-body mt-2">{insight.recommendation}</p>
      <p className="text-sm text-content-secondary mt-1">{insight.reason}</p>
      <p className="text-xs text-content-muted mt-3">
        Updated {formatDate(insight.generated_at)}
      </p>
    </div>
  )
}

function VehicleSection({ vehicle }: { vehicle: VehicleMaintenance }) {
  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-lg font-semibold text-content-heading">
          {vehicle.make} {vehicle.model} {vehicle.year}
        </h2>
        <p className="text-sm text-content-muted">
          {vehicle.registration_number}
        </p>
      </div>
      {vehicle.insights.length === 0 ? (
        <div className="bg-surface-subtle border border-border rounded-lg p-4 text-sm text-content-secondary">
          Maintenance insights for this vehicle are being prepared. Check back
          soon.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {sortInsights(vehicle.insights).map((insight) => (
            <InsightCard key={insight.task_code} insight={insight} />
          ))}
        </div>
      )}
    </section>
  )
}

export default function MaintenancePanel() {
  const { data: vehicles, isLoading } = useQuery({
    queryKey: ['maintenance-panel'],
    queryFn: getMaintenancePanel,
  })

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold text-content-heading">Maintenance</h1>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {[1, 2].map((i) => (
            <div
              key={i}
              className="bg-surface border border-border rounded-lg p-4"
            >
              <Skeleton variant="text" lines={4} />
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-content-heading">Maintenance</h1>
        <p className="text-sm text-content-secondary mt-1">
          What your vehicles need — and, just as importantly, what they don't.
        </p>
      </div>

      {!vehicles?.length ? (
        <EmptyState
          icon={<Wrench className="h-8 w-8" />}
          title="No vehicles yet"
          description="Add a vehicle to see its proactive maintenance insights here."
        />
      ) : (
        <div className="space-y-8">
          {vehicles.map((vehicle) => (
            <VehicleSection key={vehicle.vehicle_id} vehicle={vehicle} />
          ))}
        </div>
      )}
    </div>
  )
}
