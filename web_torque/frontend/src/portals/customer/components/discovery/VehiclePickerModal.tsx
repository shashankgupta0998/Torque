/**
 * VehiclePickerModal — MOD-022, §11.
 *
 * Shows when customer has 2+ vehicles.
 * Lists RC-verified vehicles as selectable cards.
 */

import { type Vehicle } from '@/services/customers'
import { Button, Card, Modal } from '@/design-system'
import { Car } from 'lucide-react'

interface Props {
  vehicles: Vehicle[]
  open: boolean
  onSelect: (vehicle: Vehicle) => void
  onClose: () => void
}

export default function VehiclePickerModal({ vehicles, open, onSelect, onClose }: Props) {
  if (!open) return null

  return (
    <Modal open={open} onClose={onClose} title="Which vehicle is having this issue?">
      <div className="space-y-3 p-1">
        {vehicles.map((v) => (
          <Card
            key={v.id}
            interactive
            className="p-4 cursor-pointer"
            onClick={() => onSelect(v)}
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-success-subtle flex items-center justify-center">
                <Car className="h-5 w-5 text-success" />
              </div>
              <div>
                <p className="text-sm font-semibold text-content-heading">
                  {v.make} {v.model}
                </p>
                <p className="text-xs text-content-secondary">
                  {v.year} &middot; {v.registration_number}
                </p>
              </div>
            </div>
          </Card>
        ))}
        <Button variant="ghost" size="sm" className="w-full mt-2" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </Modal>
  )
}
