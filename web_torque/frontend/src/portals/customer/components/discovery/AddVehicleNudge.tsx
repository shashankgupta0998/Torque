/**
 * AddVehicleNudge — MOD-022, §11.
 *
 * Banner card below results for no-vehicle customers.
 * Dismissible (session-only), CTA → Add Vehicle flow.
 *
 * AC-AISEARCH-004: Visible and non-blocking after results load.
 */

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '@/design-system'
import { Car, X } from 'lucide-react'

interface Props {
  vehicleHint?: string
}

export default function AddVehicleNudge({ vehicleHint }: Props) {
  const navigate = useNavigate()
  const [dismissed, setDismissed] = useState(false)

  if (dismissed) return null

  return (
    <div className="bg-info-subtle border border-info rounded-lg p-4 flex items-start gap-3">
      <div className="w-10 h-10 rounded-full bg-surface flex items-center justify-center shrink-0">
        <Car className="h-5 w-5 text-info" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm font-semibold text-content-heading">
          {vehicleHint ? `Searching for ${vehicleHint}?` : 'No vehicles added yet'}
        </p>
        <p className="text-xs text-content-secondary mt-0.5">
          Add {vehicleHint ? 'it' : 'your vehicle'} to your profile for personalised results and booking history tracking.
        </p>
        <Button
          size="sm"
          variant="secondary"
          className="mt-2"
          onClick={() => navigate('/customer/vehicles')}
        >
          Add Vehicle →
        </Button>
      </div>
      <button
        type="button"
        onClick={() => setDismissed(true)}
        className="text-content-muted hover:text-content-body transition-colors p-1"
        aria-label="Dismiss"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}
