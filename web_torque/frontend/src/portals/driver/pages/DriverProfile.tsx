import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { User, Phone, Mail, ShieldCheck, LogOut } from 'lucide-react'
import { Card, Button, Badge } from '@/design-system'
import { SkeletonList } from '@/design-system'
import { useAuthStore } from '@/stores/authStore'
import api from '@/services/api'

interface DriverKYCStatus {
  aadhaar_status: string
  dl_status: string
  police_verification_status: string
  overall_status: string
}

async function fetchKycStatus(): Promise<DriverKYCStatus> {
  const { data } = await api.get<DriverKYCStatus>('/driver/kyc/status')
  return data
}

function getKycBadge(status: string): { variant: 'success' | 'warning' | 'error'; label: string } {
  switch (status) {
    case 'verified':
    case 'cleared':
      return { variant: 'success', label: 'Verified' }
    case 'failed':
      return { variant: 'error', label: 'Failed' }
    case 'otp_sent':
    case 'initiated':
      return { variant: 'warning', label: 'In Progress' }
    default:
      return { variant: 'warning', label: 'Pending' }
  }
}

export default function DriverProfile() {
  const { user, clearAuth } = useAuthStore()
  const navigate = useNavigate()

  const { data: kycStatus, isLoading } = useQuery({
    queryKey: ['driverKyc'],
    queryFn: fetchKycStatus,
    staleTime: 30_000,
  })

  function handleLogout() {
    clearAuth()
    navigate('/login', { replace: true })
  }

  return (
    <div>
      <h1 className="text-xl font-semibold text-content-heading mb-4">Profile</h1>

      {/* Profile Info */}
      <Card className="mb-4">
        <Card.Body>
          <div className="flex items-center gap-4 mb-4">
            <div className="h-14 w-14 rounded-full bg-brand flex items-center justify-center text-content-inverse text-xl font-semibold shrink-0">
              {user?.full_name?.charAt(0)?.toUpperCase() ?? 'D'}
            </div>
            <div className="min-w-0">
              <h2 className="text-base font-semibold text-content-heading truncate">
                {user?.full_name ?? 'Driver'}
              </h2>
              <p className="text-sm text-content-secondary">Driver</p>
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex items-center gap-3 text-sm">
              <Phone className="h-4 w-4 text-content-muted shrink-0" />
              <span className="text-content-body">{user?.phone ?? '-'}</span>
            </div>
            <div className="flex items-center gap-3 text-sm">
              <Mail className="h-4 w-4 text-content-muted shrink-0" />
              <span className="text-content-body">{user?.email ?? 'Not set'}</span>
            </div>
            <div className="flex items-center gap-3 text-sm">
              <User className="h-4 w-4 text-content-muted shrink-0" />
              <span className="text-content-body">ID: {user?.id ?? '-'}</span>
            </div>
          </div>
        </Card.Body>
      </Card>

      {/* KYC Status */}
      <Card className="mb-4">
        <Card.Header>
          <h2 className="text-sm font-semibold text-content-heading flex items-center gap-2">
            <ShieldCheck className="h-4 w-4" />
            KYC Status
          </h2>
        </Card.Header>
        <Card.Body>
          {isLoading ? (
            <SkeletonList count={3} variant="text" />
          ) : kycStatus ? (
            <div className="space-y-3">
              {[
                { label: 'Aadhaar', status: kycStatus.aadhaar_status },
                { label: 'Driving License', status: kycStatus.dl_status },
                { label: 'Police Verification', status: kycStatus.police_verification_status },
              ].map((item) => {
                const badge = getKycBadge(item.status)
                return (
                  <div key={item.label} className="flex items-center justify-between">
                    <span className="text-sm text-content-body">{item.label}</span>
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                  </div>
                )
              })}
              <div className="pt-2 border-t border-border flex items-center justify-between">
                <span className="text-sm font-medium text-content-heading">Overall</span>
                <Badge
                  variant={kycStatus.overall_status === 'cleared' ? 'success' : 'warning'}
                >
                  {kycStatus.overall_status === 'cleared' ? 'Cleared' : 'Incomplete'}
                </Badge>
              </div>
            </div>
          ) : (
            <p className="text-sm text-content-muted">Unable to load KYC status.</p>
          )}
        </Card.Body>
      </Card>

      {/* Logout */}
      <Button
        variant="danger"
        className="w-full"
        onClick={handleLogout}
      >
        <LogOut className="h-4 w-4" />
        Logout
      </Button>
    </div>
  )
}
