import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Settings, Edit2 } from 'lucide-react'
import { Card, Button, Input, Modal } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { getConfig, updateConfig } from '@/services/admin'
import type { PlatformConfigEntry } from '@/services/admin'
import { formatDate } from '@/hooks/useFormatters'

const CONFIG_DESCRIPTIONS: Record<string, string> = {
  booking_fee: 'Base booking fee charged to customers (pre-GST), in INR',
  booking_fee_gst_rate: 'GST percentage applied on booking fee',
  torqe_gst_number: 'Torqe GST registration number',
  max_vehicles_per_customer: 'Maximum number of vehicles a customer can register',
  kyc_name_match_threshold: 'Minimum fuzzy match score (0-100) for RC owner name vs KYC name',
  bayesian_min_reviews: 'Minimum review count for Bayesian rating calculation',
  ff_pickup_enabled: 'Feature flag: enable pickup delivery mode',
  ff_custom_quotes_enabled: 'Feature flag: enable custom quote requests',
  ff_updated_quotes_enabled: 'Feature flag: enable updated quotes from providers',
  ff_online_payment_enabled: 'Feature flag: enable online payment for repair cost',
  ff_kyc_maintenance_mode: 'Feature flag: put KYC verification in maintenance mode',
  platform_fee_percent: 'Platform fee percentage on each booking',
  max_booking_advance_days: 'Maximum days in advance a booking can be scheduled',
}

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-center">
      <div className="h-16 w-16 rounded-full bg-surface-subtle flex items-center justify-center mb-4">
        <Settings className="h-8 w-8 text-content-muted" />
      </div>
      <h3 className="text-base font-medium text-content-heading mb-1">No configuration found</h3>
      <p className="text-sm text-content-secondary">Platform configuration has not been initialized.</p>
    </div>
  )
}

export default function PlatformConfigPage() {
  const queryClient = useQueryClient()
  const [editEntry, setEditEntry] = useState<PlatformConfigEntry | null>(null)
  const [editValue, setEditValue] = useState('')

  const { data: entries, isLoading } = useQuery({
    queryKey: ['adminConfig'],
    queryFn: getConfig,
  })

  const updateMut = useMutation({
    mutationFn: ({ key, value }: { key: string; value: string }) =>
      updateConfig(key, value),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminConfig'] })
      setEditEntry(null)
      setEditValue('')
    },
  })

  function handleEdit(entry: PlatformConfigEntry) {
    setEditEntry(entry)
    setEditValue(entry.value)
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Platform Configuration</h1>

      <Card>
        <div className="overflow-x-auto">
          {isLoading ? (
            <div className="p-4">
              <SkeletonList count={8} variant="table-row" />
            </div>
          ) : !entries || entries.length === 0 ? (
            <EmptyState />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Key</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Value</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden md:table-cell">Description</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider hidden lg:table-cell">Updated</th>
                  <th className="text-left px-4 py-3 text-xs font-medium text-content-secondary uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry: PlatformConfigEntry) => (
                  <tr key={entry.key} className="border-b border-border hover:bg-surface-subtle transition-colors duration-150">
                    <td className="px-4 py-3">
                      <code className="text-xs bg-surface-subtle px-1.5 py-0.5 rounded text-content-heading font-mono">
                        {entry.key}
                      </code>
                    </td>
                    <td className="px-4 py-3 text-content-heading font-medium">{entry.value}</td>
                    <td className="px-4 py-3 text-content-secondary text-xs max-w-xs hidden md:table-cell">
                      {CONFIG_DESCRIPTIONS[entry.key] ?? '-'}
                    </td>
                    <td className="px-4 py-3 text-content-muted text-xs hidden lg:table-cell">
                      {formatDate(entry.updated_at)}
                    </td>
                    <td className="px-4 py-3">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => handleEdit(entry)}
                      >
                        <Edit2 className="h-3.5 w-3.5" /> Edit
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {/* Edit Modal */}
      <Modal
        open={!!editEntry}
        onClose={() => { setEditEntry(null); setEditValue('') }}
        title="Edit Configuration"
        footer={
          <>
            <Button variant="secondary" onClick={() => { setEditEntry(null); setEditValue('') }}>
              Cancel
            </Button>
            <Button
              loading={updateMut.isPending}
              disabled={editValue === editEntry?.value}
              onClick={() => {
                if (editEntry) {
                  updateMut.mutate({ key: editEntry.key, value: editValue })
                }
              }}
            >
              Save
            </Button>
          </>
        }
      >
        {editEntry && (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-content-body mb-1.5">Key</label>
              <code className="block w-full rounded-md border border-border bg-surface-subtle text-content-body text-sm px-3 py-2 font-mono">
                {editEntry.key}
              </code>
            </div>
            <Input
              label="Value"
              value={editValue}
              onChange={(e) => setEditValue(e.target.value)}
              required
            />
            {CONFIG_DESCRIPTIONS[editEntry.key] && (
              <p className="text-xs text-content-muted">
                {CONFIG_DESCRIPTIONS[editEntry.key]}
              </p>
            )}
            {updateMut.isError && (
              <p className="text-sm text-error">Failed to update configuration. Please try again.</p>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
