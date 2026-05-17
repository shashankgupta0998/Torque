import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, Car, Loader2 } from 'lucide-react'
import { Button, Card, Input, Select } from '@/design-system'
import { initiateAadhaarKYC, verifyAadhaarOTP } from '@/services/kyc'
import { addVehicle } from '@/services/customers'
import { useKYCStatus } from '@/hooks/useKYCStatus'
import { useAuthStore } from '@/stores/authStore'
import { cn } from '@/lib/utils'

// ---------------------------------------------------------------------------
// Zod Schemas
// ---------------------------------------------------------------------------

const aadhaarSchema = z.object({
  aadhaar_number: z
    .string()
    .regex(/^\d{12}$/, 'Aadhaar number must be exactly 12 digits'),
})

const otpSchema = z.object({
  otp: z
    .string()
    .regex(/^\d{6}$/, 'OTP must be exactly 6 digits'),
})

const vehicleSchema = z.object({
  registration_number: z
    .string()
    .min(4, 'Enter a valid registration number')
    .max(15, 'Registration number too long'),
  make: z.string().min(1, 'Make is required'),
  model: z.string().min(1, 'Model is required'),
  year: z
    .string()
    .regex(/^\d{4}$/, 'Enter a valid year'),
  terrain_profile: z.enum(['city', 'highway', 'mixed', 'rough']),
  monthly_km_band: z.enum(['lt_500', '500_1500', '1500_3000', 'gt_3000']),
})

const TERRAIN_OPTIONS = [
  { value: 'city', label: 'Mostly city' },
  { value: 'highway', label: 'Mostly highway' },
  { value: 'mixed', label: 'Mixed city + highway' },
  { value: 'rough', label: 'Rough / unpaved roads' },
]

const KM_BAND_OPTIONS = [
  { value: 'lt_500', label: 'Under 500 km / month' },
  { value: '500_1500', label: '500–1,500 km / month' },
  { value: '1500_3000', label: '1,500–3,000 km / month' },
  { value: 'gt_3000', label: 'Over 3,000 km / month' },
]

type AadhaarFormData = z.infer<typeof aadhaarSchema>
type OTPFormData = z.infer<typeof otpSchema>
type VehicleFormData = z.infer<typeof vehicleSchema>

// ---------------------------------------------------------------------------
// Step Indicator
// ---------------------------------------------------------------------------

function StepIndicator({ current, total }: { current: number; total: number }) {
  return (
    <div className="flex items-center justify-center gap-2 mb-6">
      {Array.from({ length: total }, (_, i) => (
        <div key={i} className="flex items-center gap-2">
          <div
            className={cn(
              'flex items-center justify-center h-8 w-8 rounded-full text-sm font-semibold transition-colors duration-150',
              i + 1 <= current
                ? 'bg-brand text-content-inverse'
                : 'bg-surface-subtle text-content-muted border border-border',
            )}
          >
            {i + 1}
          </div>
          {i < total - 1 && (
            <div
              className={cn(
                'w-12 h-0.5',
                i + 1 < current ? 'bg-brand' : 'bg-border',
              )}
            />
          )}
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export default function KYCPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user, setUser } = useAuthStore()
  const { kycStatus, isPolling } = useKYCStatus()

  const [step, setStep] = useState<1 | 2>(1)
  const [aadhaarPhase, setAadhaarPhase] = useState<'input' | 'otp' | 'polling'>('input')
  const [sessionId, setSessionId] = useState('')

  // If KYC is already verified, move to step 2 or redirect
  const isVerified = kycStatus?.kyc_status === 'verified' || user?.kyc_status === 'verified'

  if (isVerified && step === 1) {
    setStep(2)
  }

  // ---- Step 1: Aadhaar ----
  const aadhaarForm = useForm<AadhaarFormData>()
  const otpForm = useForm<OTPFormData>()

  const initiateMutation = useMutation({
    mutationFn: (data: AadhaarFormData) => initiateAadhaarKYC(data.aadhaar_number),
    onSuccess: (res) => {
      setSessionId(res.session_id)
      setAadhaarPhase('otp')
    },
  })

  const verifyMutation = useMutation({
    mutationFn: (data: OTPFormData) => verifyAadhaarOTP(sessionId, data.otp),
    onSuccess: () => {
      setAadhaarPhase('polling')
      if (user) {
        setUser({ ...user, kyc_status: 'verified' })
      }
      setStep(2)
    },
  })

  // ---- Step 2: Add Vehicle ----
  const vehicleForm = useForm<VehicleFormData>({
    defaultValues: {
      terrain_profile: 'mixed',
      monthly_km_band: '500_1500',
    },
  })

  const vehicleMutation = useMutation({
    mutationFn: (data: VehicleFormData) =>
      addVehicle({
        registration_number: data.registration_number,
        terrain_profile: data.terrain_profile,
        monthly_km_band: data.monthly_km_band,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      navigate('/customer/dashboard', { replace: true })
    },
  })

  // ---------------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------------

  return (
    <div className="max-w-md mx-auto space-y-6">
      <div className="text-center">
        <h1 className="text-2xl font-bold text-content-heading">Complete Your Profile</h1>
        <p className="text-sm text-content-secondary mt-1">
          Verify your identity to start using Torqe
        </p>
      </div>

      <StepIndicator current={step} total={2} />

      {/* Step 1: Aadhaar Verification */}
      {step === 1 && (
        <Card className="p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-brand-light">
              <ShieldCheck className="h-5 w-5 text-brand" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-content-heading">
                Aadhaar Verification
              </h2>
              <p className="text-xs text-content-muted">Step 1 of 2</p>
            </div>
          </div>

          {aadhaarPhase === 'input' && (
            <form
              onSubmit={aadhaarForm.handleSubmit((data) => initiateMutation.mutate(data))}
              className="space-y-4"
            >
              <Input
                label="Aadhaar Number"
                placeholder="Enter 12-digit Aadhaar number"
                maxLength={12}
                error={
                  aadhaarForm.formState.errors.aadhaar_number?.message ||
                  (initiateMutation.error
                    ? (initiateMutation.error as { message?: string }).message || 'Failed to initiate KYC'
                    : undefined)
                }
                {...aadhaarForm.register('aadhaar_number', {
                  required: 'Aadhaar number is required',
                  pattern: {
                    value: /^\d{12}$/,
                    message: 'Aadhaar number must be exactly 12 digits',
                  },
                })}
              />
              <Button
                type="submit"
                loading={initiateMutation.isPending}
                className="w-full"
              >
                Send OTP
              </Button>
            </form>
          )}

          {aadhaarPhase === 'otp' && (
            <form
              onSubmit={otpForm.handleSubmit((data) => verifyMutation.mutate(data))}
              className="space-y-4"
            >
              <p className="text-sm text-content-secondary">
                An OTP has been sent to your Aadhaar-linked mobile number.
              </p>
              <Input
                label="Enter OTP"
                placeholder="6-digit OTP"
                maxLength={6}
                error={
                  otpForm.formState.errors.otp?.message ||
                  (verifyMutation.error
                    ? (verifyMutation.error as { message?: string }).message || 'Invalid OTP'
                    : undefined)
                }
                {...otpForm.register('otp', {
                  required: 'OTP is required',
                  pattern: {
                    value: /^\d{6}$/,
                    message: 'OTP must be exactly 6 digits',
                  },
                })}
              />
              <Button
                type="submit"
                loading={verifyMutation.isPending}
                className="w-full"
              >
                Verify OTP
              </Button>
              <button
                type="button"
                onClick={() => setAadhaarPhase('input')}
                className="w-full text-sm text-content-secondary hover:text-content-body transition-colors duration-150"
              >
                Re-enter Aadhaar number
              </button>
            </form>
          )}

          {aadhaarPhase === 'polling' && isPolling && (
            <div className="flex flex-col items-center gap-3 py-8">
              <Loader2 className="h-8 w-8 text-brand animate-spin" />
              <p className="text-sm text-content-secondary text-center">
                Verifying your identity... This may take a moment.
              </p>
            </div>
          )}
        </Card>
      )}

      {/* Step 2: Add First Vehicle */}
      {step === 2 && (
        <Card className="p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="flex items-center justify-center h-10 w-10 rounded-lg bg-success-bg">
              <Car className="h-5 w-5 text-success" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-content-heading">
                Add Your Vehicle
              </h2>
              <p className="text-xs text-content-muted">Step 2 of 2</p>
            </div>
          </div>

          <form
            onSubmit={vehicleForm.handleSubmit((data) => vehicleMutation.mutate(data))}
            className="space-y-4"
          >
            <Input
              label="Registration Number"
              placeholder="e.g. KA01AB1234"
              error={vehicleForm.formState.errors.registration_number?.message}
              {...vehicleForm.register('registration_number', {
                required: 'Registration number is required',
                minLength: { value: 4, message: 'Enter a valid registration number' },
              })}
            />
            <div className="grid grid-cols-2 gap-3">
              <Input
                label="Make"
                placeholder="e.g. Maruti"
                error={vehicleForm.formState.errors.make?.message}
                {...vehicleForm.register('make', {
                  required: 'Make is required',
                })}
              />
              <Input
                label="Model"
                placeholder="e.g. Swift"
                error={vehicleForm.formState.errors.model?.message}
                {...vehicleForm.register('model', {
                  required: 'Model is required',
                })}
              />
            </div>
            <Input
              label="Year"
              placeholder="e.g. 2022"
              maxLength={4}
              error={vehicleForm.formState.errors.year?.message}
              {...vehicleForm.register('year', {
                required: 'Year is required',
                pattern: {
                  value: /^\d{4}$/,
                  message: 'Enter a valid year',
                },
              })}
            />
            <Select
              label="Primary terrain"
              options={TERRAIN_OPTIONS}
              {...vehicleForm.register('terrain_profile')}
            />
            <Select
              label="Monthly distance"
              options={KM_BAND_OPTIONS}
              {...vehicleForm.register('monthly_km_band')}
            />

            {vehicleMutation.error && (
              <p className="text-sm text-error">
                {(vehicleMutation.error as { message?: string }).message || 'Failed to add vehicle'}
              </p>
            )}

            <Button
              type="submit"
              loading={vehicleMutation.isPending}
              className="w-full"
            >
              Add Vehicle & Continue
            </Button>

            <button
              type="button"
              onClick={() => navigate('/customer/dashboard', { replace: true })}
              className="w-full text-sm text-content-secondary hover:text-content-body transition-colors duration-150"
            >
              Skip for now
            </button>
          </form>
        </Card>
      )}
    </div>
  )
}
