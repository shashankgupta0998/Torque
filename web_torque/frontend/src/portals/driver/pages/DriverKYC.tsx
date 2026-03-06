import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod/v4'
import { zodResolver } from '@hookform/resolvers/zod'
import { ShieldCheck, CheckCircle, Clock, AlertCircle } from 'lucide-react'
import { Card, Button, Input } from '@/design-system'
import { SkeletonList } from '@/design-system'
import api from '@/services/api'
import { cn } from '@/lib/utils'

// ---------------------------------------------------------------------------
// Types & Schemas
// ---------------------------------------------------------------------------

interface DriverKYCStatus {
  aadhaar_status: 'pending' | 'otp_sent' | 'verified' | 'failed'
  dl_status: 'pending' | 'verified' | 'failed'
  police_verification_status: 'pending' | 'initiated' | 'cleared' | 'failed'
  overall_status: 'pending' | 'aadhaar_verified' | 'dl_verified' | 'cleared'
}

const aadhaarSchema = z.object({
  aadhaar_number: z
    .string()
    .regex(/^\d{12}$/, 'Aadhaar number must be exactly 12 digits'),
})

const otpSchema = z.object({
  otp: z.string().regex(/^\d{6}$/, 'OTP must be exactly 6 digits'),
})

const dlSchema = z.object({
  dl_number: z
    .string()
    .min(10, 'Enter a valid Driving License number')
    .max(20, 'Enter a valid Driving License number'),
  date_of_birth: z.string().min(1, 'Date of birth is required'),
})

type AadhaarFormData = z.infer<typeof aadhaarSchema>
type OTPFormData = z.infer<typeof otpSchema>
type DLFormData = z.infer<typeof dlSchema>

// ---------------------------------------------------------------------------
// API functions
// ---------------------------------------------------------------------------

async function fetchKycStatus(): Promise<DriverKYCStatus> {
  const { data } = await api.get<DriverKYCStatus>('/driver/kyc/status')
  return data
}

async function initiateAadhaar(aadhaar_number: string): Promise<void> {
  await api.post('/driver/kyc/aadhaar/initiate', { aadhaar_number })
}

async function verifyAadhaarOtp(otp: string): Promise<void> {
  await api.post('/driver/kyc/aadhaar/verify', { otp })
}

async function verifyDL(dl_number: string, date_of_birth: string): Promise<void> {
  await api.post('/driver/kyc/driving-licence', { dl_number, date_of_birth })
}

async function initiatePoliceVerification(): Promise<void> {
  await api.post('/driver/kyc/police-verification/initiate')
}

// ---------------------------------------------------------------------------
// Step components
// ---------------------------------------------------------------------------

function StepIndicator({ currentStep }: { currentStep: number }) {
  return (
    <div className="mb-6">
      <p className="text-sm text-content-secondary mb-2">Step {currentStep} of 3</p>
      <div className="flex gap-2">
        {[1, 2, 3].map((step) => (
          <div
            key={step}
            className={cn(
              'h-2 flex-1 rounded-full transition-colors duration-150',
              step <= currentStep ? 'bg-brand' : 'bg-surface-subtle'
            )}
          />
        ))}
      </div>
    </div>
  )
}

function StatusIcon({ status }: { status: string }) {
  if (status === 'verified' || status === 'cleared') {
    return <CheckCircle className="h-5 w-5 text-success" />
  }
  if (status === 'failed') {
    return <AlertCircle className="h-5 w-5 text-error" />
  }
  if (status === 'otp_sent' || status === 'initiated') {
    return <Clock className="h-5 w-5 text-warning" />
  }
  return <Clock className="h-5 w-5 text-content-muted" />
}

function Step1Aadhaar({
  kycStatus,
  onComplete,
}: {
  kycStatus: DriverKYCStatus
  onComplete: () => void
}) {
  const [otpSent, setOtpSent] = useState(kycStatus.aadhaar_status === 'otp_sent')
  const queryClient = useQueryClient()

  const aadhaarForm = useForm<AadhaarFormData>({
    resolver: zodResolver(aadhaarSchema),
    defaultValues: { aadhaar_number: '' },
  })

  const otpForm = useForm<OTPFormData>({
    resolver: zodResolver(otpSchema),
    defaultValues: { otp: '' },
  })

  const initiateMut = useMutation({
    mutationFn: (data: AadhaarFormData) => initiateAadhaar(data.aadhaar_number),
    onSuccess: () => {
      setOtpSent(true)
      queryClient.invalidateQueries({ queryKey: ['driverKyc'] })
    },
  })

  const verifyMut = useMutation({
    mutationFn: (data: OTPFormData) => verifyAadhaarOtp(data.otp),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['driverKyc'] })
      onComplete()
    },
  })

  if (kycStatus.aadhaar_status === 'verified') {
    return (
      <Card>
        <Card.Body>
          <div className="flex items-center gap-3">
            <CheckCircle className="h-6 w-6 text-success" />
            <div>
              <p className="text-sm font-medium text-content-heading">Aadhaar Verified</p>
              <p className="text-xs text-content-secondary">Your Aadhaar has been verified successfully.</p>
            </div>
          </div>
        </Card.Body>
      </Card>
    )
  }

  return (
    <Card>
      <Card.Header>
        <h2 className="text-base font-semibold text-content-heading flex items-center gap-2">
          <ShieldCheck className="h-5 w-5" />
          Aadhaar Verification
        </h2>
      </Card.Header>
      <Card.Body>
        {!otpSent ? (
          <form onSubmit={aadhaarForm.handleSubmit((data) => initiateMut.mutate(data))}>
            <Input
              label="Aadhaar Number"
              placeholder="Enter 12-digit Aadhaar number"
              maxLength={12}
              required
              error={aadhaarForm.formState.errors.aadhaar_number?.message}
              {...aadhaarForm.register('aadhaar_number')}
            />
            <Button
              type="submit"
              className="mt-4 w-full"
              loading={initiateMut.isPending}
            >
              Send OTP
            </Button>
            {initiateMut.isError && (
              <p className="mt-2 text-sm text-error">
                Failed to send OTP. Please try again.
              </p>
            )}
          </form>
        ) : (
          <form onSubmit={otpForm.handleSubmit((data) => verifyMut.mutate(data))}>
            <p className="text-sm text-content-secondary mb-3">
              An OTP has been sent to your Aadhaar-linked mobile number.
            </p>
            <Input
              label="OTP"
              placeholder="Enter 6-digit OTP"
              maxLength={6}
              required
              error={otpForm.formState.errors.otp?.message}
              {...otpForm.register('otp')}
            />
            <Button
              type="submit"
              className="mt-4 w-full"
              loading={verifyMut.isPending}
            >
              Verify OTP
            </Button>
            {verifyMut.isError && (
              <p className="mt-2 text-sm text-error">
                Invalid OTP. Please try again.
              </p>
            )}
          </form>
        )}
      </Card.Body>
    </Card>
  )
}

function Step2DrivingLicense({
  kycStatus,
  onComplete,
}: {
  kycStatus: DriverKYCStatus
  onComplete: () => void
}) {
  const queryClient = useQueryClient()

  const form = useForm<DLFormData>({
    resolver: zodResolver(dlSchema),
    defaultValues: { dl_number: '', date_of_birth: '' },
  })

  const mutation = useMutation({
    mutationFn: (data: DLFormData) => verifyDL(data.dl_number, data.date_of_birth),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['driverKyc'] })
      onComplete()
    },
  })

  if (kycStatus.dl_status === 'verified') {
    return (
      <Card>
        <Card.Body>
          <div className="flex items-center gap-3">
            <CheckCircle className="h-6 w-6 text-success" />
            <div>
              <p className="text-sm font-medium text-content-heading">Driving License Verified</p>
              <p className="text-xs text-content-secondary">Your DL has been verified successfully.</p>
            </div>
          </div>
        </Card.Body>
      </Card>
    )
  }

  return (
    <Card>
      <Card.Header>
        <h2 className="text-base font-semibold text-content-heading flex items-center gap-2">
          <ShieldCheck className="h-5 w-5" />
          Driving License Verification
        </h2>
      </Card.Header>
      <Card.Body>
        <form onSubmit={form.handleSubmit((data) => mutation.mutate(data))}>
          <div className="space-y-4">
            <Input
              label="Driving License Number"
              placeholder="Enter your DL number"
              required
              error={form.formState.errors.dl_number?.message}
              {...form.register('dl_number')}
            />
            <Input
              label="Date of Birth"
              type="date"
              required
              error={form.formState.errors.date_of_birth?.message}
              {...form.register('date_of_birth')}
            />
          </div>
          <Button
            type="submit"
            className="mt-4 w-full"
            loading={mutation.isPending}
          >
            Verify Driving License
          </Button>
          {mutation.isError && (
            <p className="mt-2 text-sm text-error">
              Verification failed. Please check your details and try again.
            </p>
          )}
        </form>
      </Card.Body>
    </Card>
  )
}

function Step3PoliceVerification({
  kycStatus,
}: {
  kycStatus: DriverKYCStatus
}) {
  const queryClient = useQueryClient()

  const mutation = useMutation({
    mutationFn: () => initiatePoliceVerification(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['driverKyc'] })
    },
  })

  if (kycStatus.police_verification_status === 'cleared') {
    return (
      <Card>
        <Card.Body>
          <div className="flex items-center gap-3">
            <CheckCircle className="h-6 w-6 text-success" />
            <div>
              <p className="text-sm font-medium text-content-heading">Police Verification Cleared</p>
              <p className="text-xs text-content-secondary">Your police verification has been cleared.</p>
            </div>
          </div>
        </Card.Body>
      </Card>
    )
  }

  if (kycStatus.police_verification_status === 'initiated') {
    return (
      <Card>
        <Card.Body>
          <div className="flex items-center gap-3">
            <Clock className="h-6 w-6 text-warning animate-pulse" />
            <div>
              <p className="text-sm font-medium text-content-heading">Verification in Progress</p>
              <p className="text-xs text-content-secondary">
                Your police verification is being processed. This may take a few hours.
                This page will update automatically.
              </p>
            </div>
          </div>
        </Card.Body>
      </Card>
    )
  }

  return (
    <Card>
      <Card.Header>
        <h2 className="text-base font-semibold text-content-heading flex items-center gap-2">
          <ShieldCheck className="h-5 w-5" />
          Police Verification
        </h2>
      </Card.Header>
      <Card.Body>
        <p className="text-sm text-content-secondary mb-4">
          Police verification is the final step. Once initiated, it will be processed
          by the authorities and may take a few hours.
        </p>
        <Button
          className="w-full"
          onClick={() => mutation.mutate()}
          loading={mutation.isPending}
        >
          Initiate Police Verification
        </Button>
        {mutation.isError && (
          <p className="mt-2 text-sm text-error">
            Failed to initiate verification. Please try again.
          </p>
        )}
      </Card.Body>
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export default function DriverKYC() {
  const navigate = useNavigate()

  const { data: kycStatus, isLoading } = useQuery({
    queryKey: ['driverKyc'],
    queryFn: fetchKycStatus,
    refetchInterval: 5_000,
  })

  // On all 3 cleared, redirect to tasks
  useEffect(() => {
    if (kycStatus?.overall_status === 'cleared') {
      navigate('/driver/tasks', { replace: true })
    }
  }, [kycStatus?.overall_status, navigate])

  if (isLoading || !kycStatus) {
    return (
      <div>
        <h1 className="text-xl font-semibold text-content-heading mb-4">
          Identity Verification
        </h1>
        <SkeletonList count={3} variant="card" />
      </div>
    )
  }

  // Determine current step
  let currentStep = 1
  if (kycStatus.aadhaar_status === 'verified') currentStep = 2
  if (kycStatus.dl_status === 'verified') currentStep = 3

  return (
    <div>
      <h1 className="text-xl font-semibold text-content-heading mb-2">
        Identity Verification
      </h1>
      <p className="text-sm text-content-secondary mb-4">
        Complete all three steps to start receiving tasks.
      </p>

      <StepIndicator currentStep={currentStep} />

      {/* Summary of all steps */}
      <div className="mb-6 space-y-2">
        {[
          { label: 'Aadhaar Verification', status: kycStatus.aadhaar_status },
          { label: 'Driving License', status: kycStatus.dl_status },
          { label: 'Police Verification', status: kycStatus.police_verification_status },
        ].map((item) => (
          <div
            key={item.label}
            className="flex items-center justify-between p-3 bg-surface border border-border rounded-md"
          >
            <span className="text-sm text-content-body">{item.label}</span>
            <StatusIcon status={item.status} />
          </div>
        ))}
      </div>

      {/* Active Step */}
      <div className="space-y-4">
        {currentStep === 1 && (
          <Step1Aadhaar kycStatus={kycStatus} onComplete={() => {}} />
        )}
        {currentStep === 2 && (
          <Step2DrivingLicense kycStatus={kycStatus} onComplete={() => {}} />
        )}
        {currentStep === 3 && (
          <Step3PoliceVerification kycStatus={kycStatus} />
        )}
      </div>
    </div>
  )
}
