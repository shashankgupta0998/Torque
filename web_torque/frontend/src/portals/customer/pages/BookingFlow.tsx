import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, Car, Wrench, CalendarDays, FileCheck } from 'lucide-react'
import {
  Button,
  Card,
  Skeleton,
} from '@/design-system'
import { getVehicles, type Vehicle } from '@/services/customers'
import { getProviderServices, getProvider, type ProviderService } from '@/services/providers'
import { getBookingSlots, createBooking, type CreateBookingDTO } from '@/services/bookings'
import { format, addDays } from 'date-fns'
import { cn } from '@/lib/utils'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatINR(value: number): string {
  return value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function generateIdempotencyKey(): string {
  return `bk_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`
}

// ---------------------------------------------------------------------------
// Step indicator
// ---------------------------------------------------------------------------

const STEPS = [
  { label: 'Vehicle', icon: Car },
  { label: 'Service', icon: Wrench },
  { label: 'Schedule', icon: CalendarDays },
  { label: 'Confirm', icon: FileCheck },
]

function StepBar({ current }: { current: number }) {
  return (
    <div className="flex items-center justify-between mb-6">
      {STEPS.map((step, idx) => {
        const completed = idx < current
        const active = idx === current
        return (
          <div key={step.label} className="flex flex-col items-center flex-1">
            <div className="flex items-center w-full">
              {idx > 0 && (
                <div className={cn('flex-1 h-0.5', completed || active ? 'bg-brand' : 'bg-border')} />
              )}
              <div
                className={cn(
                  'flex items-center justify-center h-8 w-8 rounded-full text-xs font-semibold shrink-0 transition-colors duration-150',
                  completed && 'bg-brand text-content-inverse',
                  active && 'bg-brand text-content-inverse ring-2 ring-brand-muted',
                  !completed && !active && 'bg-surface-subtle text-content-muted border border-border',
                )}
              >
                {completed ? <Check className="h-4 w-4" /> : <step.icon className="h-4 w-4" />}
              </div>
              {idx < STEPS.length - 1 && (
                <div className={cn('flex-1 h-0.5', completed ? 'bg-brand' : 'bg-border')} />
              )}
            </div>
            <span className={cn('text-xs mt-1', active ? 'text-brand font-semibold' : 'text-content-muted')}>
              {step.label}
            </span>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export default function BookingFlow() {
  const { providerId } = useParams<{ providerId: string }>()
  const navigate = useNavigate()
  const providerIdNum = parseInt(providerId!, 10)

  const [step, setStep] = useState(0)
  const [selectedVehicle, setSelectedVehicle] = useState<Vehicle | null>(null)
  const [selectedService, setSelectedService] = useState<ProviderService | null>(null)
  const [deliveryMode, setDeliveryMode] = useState<'walk_in' | 'pickup'>('walk_in')
  const [pickupTncAccepted, setPickupTncAccepted] = useState(false)
  const [selectedDate, setSelectedDate] = useState(format(addDays(new Date(), 1), 'yyyy-MM-dd'))
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null)

  // --- Data queries ---
  const { data: provider } = useQuery({
    queryKey: ['provider', providerIdNum],
    queryFn: () => getProvider(providerIdNum),
    enabled: !isNaN(providerIdNum),
  })

  const { data: vehicles, isLoading: loadingVehicles } = useQuery({
    queryKey: ['vehicles'],
    queryFn: getVehicles,
  })

  const { data: services, isLoading: loadingServices } = useQuery({
    queryKey: ['provider-services', providerIdNum],
    queryFn: () => getProviderServices(providerIdNum),
    enabled: !isNaN(providerIdNum),
  })

  const { data: slots, isLoading: loadingSlots } = useQuery({
    queryKey: ['provider-slots', providerIdNum, selectedDate],
    queryFn: () => getBookingSlots(providerIdNum, selectedDate),
    enabled: !isNaN(providerIdNum) && step === 2,
  })

  // --- Booking mutation ---
  const bookMutation = useMutation({
    mutationFn: (payload: CreateBookingDTO) => createBooking(payload),
    onSuccess: (booking) => {
      navigate(`/customer/bookings/${booking.id}`, { replace: true })
    },
  })

  // --- Price calculations ---
  const repairCost = selectedService ? parseFloat(selectedService.price) : 0
  const cgst = repairCost * 0.09
  const sgst = repairCost * 0.09
  const platformFeeBase = 50
  const platformFeeGST = platformFeeBase * 0.18
  const totalPayNow = platformFeeBase + platformFeeGST
  // --- Dates for picker ---
  const datePicker = Array.from({ length: 7 }, (_, i) => {
    const date = addDays(new Date(), i + 1)
    return {
      value: format(date, 'yyyy-MM-dd'),
      label: format(date, 'EEE, dd MMM'),
    }
  })

  // --- Navigation helpers ---
  const canProceed = (): boolean => {
    switch (step) {
      case 0:
        return !!selectedVehicle
      case 1:
        return !!selectedService && (deliveryMode !== 'pickup' || pickupTncAccepted)
      case 2:
        return !!selectedSlot
      case 3:
        return true
      default:
        return false
    }
  }

  const handleNext = () => {
    if (step < 3) setStep(step + 1)
  }

  const handleBack = () => {
    if (step > 0) setStep(step - 1)
    else navigate(-1)
  }

  const handleSubmit = () => {
    if (!selectedVehicle || !selectedService || !selectedSlot) return

    const scheduledAt = `${selectedDate}T${selectedSlot}:00`

    bookMutation.mutate({
      provider_id: providerIdNum,
      vehicle_id: selectedVehicle.id,
      service_id: selectedService.id,
      delivery_mode: deliveryMode,
      scheduled_at: scheduledAt,
      pickup_tnc_accepted: deliveryMode === 'pickup' ? pickupTncAccepted : undefined,
      idempotency_key: generateIdempotencyKey(),
    })
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={handleBack}
          className="p-2 rounded-md hover:bg-surface-subtle transition-colors duration-150"
          aria-label="Go back"
        >
          <ArrowLeft className="h-5 w-5 text-content-secondary" />
        </button>
        <div>
          <h1 className="text-xl font-bold text-content-heading">Book a Service</h1>
          <p className="text-sm text-content-secondary">
            {provider?.business_name || 'Provider'}
          </p>
        </div>
      </div>

      <StepBar current={step} />

      {/* Step 0: Select Vehicle */}
      {step === 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-semibold text-content-heading">Select Your Vehicle</h2>
          {loadingVehicles ? (
            <Skeleton variant="card" />
          ) : !vehicles?.length ? (
            <Card className="p-6 text-center">
              <p className="text-sm text-content-secondary mb-3">
                You need to add a vehicle first.
              </p>
              <Button onClick={() => navigate('/customer/vehicles')}>Add Vehicle</Button>
            </Card>
          ) : (
            <div className="space-y-2">
              {vehicles.map((v) => (
                <Card
                  key={v.id}
                  interactive
                  className={cn(
                    'p-4 cursor-pointer flex items-center gap-3',
                    selectedVehicle?.id === v.id && 'ring-2 ring-brand',
                  )}
                  onClick={() => setSelectedVehicle(v)}
                >
                  <Car className="h-5 w-5 text-content-muted shrink-0" />
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-content-heading">
                      {v.make} {v.model} ({v.year})
                    </p>
                    <p className="text-xs text-content-muted">{v.registration_number}</p>
                  </div>
                  {selectedVehicle?.id === v.id && (
                    <Check className="h-5 w-5 text-brand ml-auto shrink-0" />
                  )}
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Step 1: Select Service + Delivery Mode */}
      {step === 1 && (
        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-content-heading">Select Service</h2>
          {loadingServices ? (
            <Skeleton variant="card" />
          ) : (
            <div className="space-y-2">
              {services?.filter((s) => s.is_active).map((s) => (
                <Card
                  key={s.id}
                  interactive
                  className={cn(
                    'p-4 cursor-pointer flex items-center justify-between',
                    selectedService?.id === s.id && 'ring-2 ring-brand',
                  )}
                  onClick={() => setSelectedService(s)}
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-content-heading">{s.name}</p>
                    <p className="text-xs text-content-muted">~{s.estimated_duration_minutes} min</p>
                  </div>
                  <span className="text-sm font-semibold text-content-heading shrink-0">
                    &#8377;{formatINR(parseFloat(s.price))}
                  </span>
                </Card>
              ))}
            </div>
          )}

          {/* Delivery mode */}
          <div className="space-y-2">
            <h3 className="text-sm font-medium text-content-body">Delivery Mode</h3>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => {
                  setDeliveryMode('walk_in')
                  setPickupTncAccepted(false)
                }}
                className={cn(
                  'flex-1 p-3 rounded-md border text-sm font-medium transition-colors duration-150',
                  deliveryMode === 'walk_in'
                    ? 'border-brand bg-brand-light text-brand'
                    : 'border-border text-content-secondary hover:bg-surface-subtle',
                )}
              >
                Drop-off
              </button>
              {provider?.pickup_enabled && (
                <button
                  type="button"
                  onClick={() => setDeliveryMode('pickup')}
                  className={cn(
                    'flex-1 p-3 rounded-md border text-sm font-medium transition-colors duration-150',
                    deliveryMode === 'pickup'
                      ? 'border-brand bg-brand-light text-brand'
                      : 'border-border text-content-secondary hover:bg-surface-subtle',
                  )}
                >
                  Pickup
                </button>
              )}
            </div>
          </div>

          {/* Pickup T&C (BR-PICKUP-001) */}
          {deliveryMode === 'pickup' && (
            <div className="flex items-start gap-3 p-4 bg-warning-bg border border-warning rounded-lg">
              <input
                type="checkbox"
                id="pickup-tnc"
                checked={pickupTncAccepted}
                onChange={(e) => setPickupTncAccepted(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-brand rounded"
              />
              <label htmlFor="pickup-tnc" className="text-sm text-content-body">
                I understand that <strong>{provider?.business_name}</strong> is responsible
                for my vehicle during pickup and drop-off, and that any damage during
                transport is the provider's liability. I agree to the pickup terms and conditions.
              </label>
            </div>
          )}
        </div>
      )}

      {/* Step 2: Select Date + Time Slot */}
      {step === 2 && (
        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-content-heading">Select Date & Time</h2>

          {/* Date picker */}
          <div className="flex gap-2 overflow-x-auto pb-2">
            {datePicker.map((d) => (
              <button
                key={d.value}
                type="button"
                onClick={() => {
                  setSelectedDate(d.value)
                  setSelectedSlot(null)
                }}
                className={cn(
                  'px-3 py-2 rounded-md text-sm font-medium whitespace-nowrap transition-colors duration-150',
                  selectedDate === d.value
                    ? 'bg-brand text-content-inverse'
                    : 'bg-surface-subtle text-content-secondary hover:bg-border',
                )}
              >
                {d.label}
              </button>
            ))}
          </div>

          {/* Time slots */}
          {loadingSlots ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
                <div key={i} className="bg-surface-subtle animate-pulse rounded-md h-10" />
              ))}
            </div>
          ) : !slots?.length ? (
            <p className="text-sm text-content-muted">No available slots on this date.</p>
          ) : (
            <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-2">
              {slots.map((slot) => (
                <button
                  key={slot.time}
                  type="button"
                  disabled={!slot.available}
                  onClick={() => setSelectedSlot(slot.time)}
                  className={cn(
                    'px-3 py-2 rounded-md text-sm text-center font-medium transition-colors duration-150',
                    !slot.available && 'bg-surface-subtle text-content-disabled cursor-not-allowed',
                    slot.available && selectedSlot !== slot.time && 'bg-success-bg text-success hover:ring-2 hover:ring-success',
                    selectedSlot === slot.time && 'bg-brand text-content-inverse ring-2 ring-brand',
                  )}
                >
                  {slot.time}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Step 3: Review & Confirm */}
      {step === 3 && (
        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-content-heading">Review & Confirm</h2>

          <Card className="p-4 space-y-3">
            <div className="flex justify-between text-sm">
              <span className="text-content-secondary">Vehicle</span>
              <span className="text-content-heading font-medium">
                {selectedVehicle?.make} {selectedVehicle?.model} ({selectedVehicle?.registration_number})
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-content-secondary">Service</span>
              <span className="text-content-heading font-medium">{selectedService?.name}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-content-secondary">Provider</span>
              <span className="text-content-heading font-medium">{provider?.business_name}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-content-secondary">Date & Time</span>
              <span className="text-content-heading font-medium">
                {format(new Date(selectedDate), 'dd MMM yyyy')} at {selectedSlot}
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-content-secondary">Delivery</span>
              <span className="text-content-heading font-medium capitalize">
                {deliveryMode === 'walk_in' ? 'Drop-off' : 'Pickup'}
              </span>
            </div>
          </Card>

          {/* GST Breakdown */}
          <Card className="p-4 space-y-2">
            <h3 className="text-lg font-semibold text-content-heading">Payment Summary</h3>
            <div className="flex justify-between text-sm text-content-body">
              <span>Base Repair Cost</span>
              <span>&#8377;{formatINR(repairCost)}</span>
            </div>
            <div className="flex justify-between text-sm text-content-secondary">
              <span>CGST (9%)</span>
              <span>&#8377;{formatINR(cgst)}</span>
            </div>
            <div className="flex justify-between text-sm text-content-secondary">
              <span>SGST (9%)</span>
              <span>&#8377;{formatINR(sgst)}</span>
            </div>
            <div className="border-t border-border pt-2 flex justify-between text-sm text-content-body">
              <span>Booking Fee (base)</span>
              <span>&#8377;{formatINR(platformFeeBase)}</span>
            </div>
            <div className="flex justify-between text-sm text-content-secondary">
              <span>GST (18%) on Booking Fee</span>
              <span>&#8377;{formatINR(platformFeeGST)}</span>
            </div>
            <div className="border-t border-border pt-2 flex justify-between text-sm font-semibold text-content-heading">
              <span>Pay Now (Booking Fee + GST)</span>
              <span>&#8377;{formatINR(totalPayNow)}</span>
            </div>
            <p className="text-xs text-content-muted pt-1">
              Repair cost of &#8377;{formatINR(repairCost + cgst + sgst)} is paid after service completion.
            </p>
          </Card>

          {bookMutation.error && (
            <p className="text-sm text-error">
              {(bookMutation.error as { message?: string }).message || 'Failed to create booking'}
            </p>
          )}
        </div>
      )}

      {/* Navigation buttons */}
      <div className="flex items-center justify-between gap-3 pt-2">
        <Button variant="ghost" onClick={handleBack}>
          <ArrowLeft className="h-4 w-4 mr-1" />
          Back
        </Button>

        {step < 3 ? (
          <Button
            variant="primary"
            disabled={!canProceed()}
            onClick={handleNext}
          >
            Next
            <ArrowRight className="h-4 w-4 ml-1" />
          </Button>
        ) : (
          <Button
            variant="primary"
            onClick={handleSubmit}
            loading={bookMutation.isPending}
          >
            Confirm & Pay &#8377;{formatINR(totalPayNow)}
          </Button>
        )}
      </div>
    </div>
  )
}
