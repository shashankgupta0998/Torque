import { useState } from 'react'
import { Outlet, NavLink, Navigate, useLocation } from 'react-router-dom'
import { ClipboardList, ShieldCheck, UserCircle } from 'lucide-react'
import { ThemeToggle } from '@/design-system'
import { useAuthStore } from '@/stores/authStore'
import { useQuery } from '@tanstack/react-query'
import api from '@/services/api'
import { cn } from '@/lib/utils'

interface DriverKYCStatus {
  aadhaar_status: string
  dl_status: string
  police_verification_status: string
  overall_status: string
}

async function fetchDriverKycStatus(): Promise<DriverKYCStatus> {
  const { data } = await api.get<DriverKYCStatus>('/driver/kyc/status')
  return data
}

const NAV_ITEMS = [
  { to: '/driver/tasks', label: 'Tasks', icon: ClipboardList },
  { to: '/driver/kyc', label: 'KYC', icon: ShieldCheck },
  { to: '/driver/profile', label: 'Profile', icon: UserCircle },
] as const

export default function DriverLayout() {
  const { user } = useAuthStore()
  const [_avatarError] = useState(false)
  const location = useLocation()

  const { data: kycStatus, isLoading: kycLoading } = useQuery({
    queryKey: ['driverKyc'],
    queryFn: fetchDriverKycStatus,
    enabled: !!user && user.role === 'driver',
    staleTime: 30_000,
  })

  // KYC Gate: if driver kyc overall_status !== 'cleared', redirect to /driver/kyc
  // But allow the /driver/kyc route itself and /driver/profile
  const isKycCleared = kycStatus?.overall_status === 'cleared'
  const isKycOrProfileRoute = location.pathname.startsWith('/driver/kyc') || location.pathname.startsWith('/driver/profile')

  if (!kycLoading && kycStatus && !isKycCleared && !isKycOrProfileRoute) {
    return <Navigate to="/driver/kyc" replace />
  }

  return (
    <div className="bg-surface-page min-h-screen flex flex-col">
      {/* Top bar */}
      <header className="bg-surface border-b border-border px-4 py-3 flex items-center justify-between">
        <span className="text-lg font-semibold text-content-heading">Torqe Driver</span>
        <div className="flex items-center gap-3">
          <ThemeToggle />
          <div
            className={cn(
              'h-8 w-8 rounded-full bg-brand flex items-center justify-center',
              'text-content-inverse text-sm font-medium'
            )}
          >
            {user?.full_name?.charAt(0)?.toUpperCase() ?? 'D'}
          </div>
        </div>
      </header>

      {/* Content */}
      <main className="max-w-lg mx-auto w-full px-4 py-4 flex-1 pb-20">
        <Outlet />
      </main>

      {/* Bottom navigation (fixed) */}
      <nav className="fixed bottom-0 left-0 right-0 bg-surface border-t border-border z-40">
        <div className="max-w-lg mx-auto flex">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                cn(
                  'flex-1 flex flex-col items-center gap-1 py-2.5 text-xs font-medium transition-colors duration-150',
                  isActive
                    ? 'text-brand'
                    : 'text-content-muted hover:text-content-secondary'
                )
              }
            >
              <item.icon className="h-5 w-5" />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  )
}
