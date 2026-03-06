/**
 * VehicleHintInput — MOD-022, §11.
 *
 * Shows when customer has no vehicles.
 * Free text input: "Which vehicle are you searching for?"
 */

import { useState } from 'react'
import { Button, Input } from '@/design-system'
import { Car } from 'lucide-react'

interface Props {
  onSubmit: (hint: string) => void
  onCancel: () => void
}

export default function VehicleHintInput({ onSubmit, onCancel }: Props) {
  const [hint, setHint] = useState('')

  return (
    <div className="bg-surface border border-border rounded-lg p-4 space-y-3">
      <div className="flex items-center gap-2">
        <Car className="h-5 w-5 text-brand" />
        <p className="text-sm font-semibold text-content-heading">
          Which vehicle are you searching for?
        </p>
      </div>
      <Input
        placeholder="e.g. Honda City 2021"
        value={hint}
        onChange={(e) => setHint(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && hint.trim()) onSubmit(hint.trim())
        }}
      />
      <div className="flex gap-2">
        <Button
          size="sm"
          disabled={!hint.trim()}
          onClick={() => onSubmit(hint.trim())}
        >
          Search
        </Button>
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  )
}
