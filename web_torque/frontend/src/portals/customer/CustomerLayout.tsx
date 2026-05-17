import { useState, useRef, useEffect } from 'react'
import { Outlet, Navigate, NavLink, useNavigate, useLocation } from 'react-router-dom'
import {
  Home,
  CalendarDays,
  Search,
  Car,
  User,
  Bell,
  LogOut,
  ChevronDown,
} from 'lucide-react'
import { Avatar, ThemeToggle } from '@/design-system'
import AgentWidget from './components/agent/AgentWidget'
import { useAuthStore } from '@/stores/authStore'
import { useNotificationStore } from '@/stores/notificationStore'
import { useNotificationPoll } from '@/hooks/useNotificationPoll'
import { cn } from '@/lib/utils'

const NAV_LINKS = [
  { to: '/customer/dashboard', label: 'Dashboard' },
  { to: '/customer/bookings', label: 'Bookings' },
  { to: '/customer/vehicles', label: 'Vehicles' },
  { to: '/customer/maintenance', label: 'Maintenance' },
  { to: '/customer/search', label: 'Search' },
] as const

const MOBILE_TABS = [
  { to: '/customer/dashboard', label: 'Home', icon: Home },
  { to: '/customer/bookings', label: 'Bookings', icon: CalendarDays },
  { to: '/customer/search', label: 'Search', icon: Search },
  { to: '/customer/vehicles', label: 'Vehicles', icon: Car },
  { to: '/customer/profile', label: 'Profile', icon: User },
] as const

export default function CustomerLayout() {
  const { user, clearAuth } = useAuthStore()
  const unreadCount = useNotificationStore((s) => s.unreadCount)
  const navigate = useNavigate()
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const dropdownRef = useRef<HTMLDivElement>(null)

  useNotificationPoll()

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  if (!user) {
    return <Navigate to="/login" replace />
  }

  const location = useLocation()

  if (user.role === 'customer' && user.kyc_status !== 'verified') {
    const isKYCRoute = location.pathname.startsWith('/customer/kyc')
    if (!isKYCRoute) {
      return <Navigate to="/customer/kyc" replace />
    }
  }

  const handleLogout = () => {
    clearAuth()
    navigate('/login', { replace: true })
  }

  return (
    <div className="bg-surface-page min-h-screen pb-16 md:pb-0">
      {/* Desktop top navbar */}
      <nav className="bg-surface border-b border-border sticky top-0 z-40">
        <div className="max-w-6xl mx-auto px-4 md:px-6 flex items-center justify-between h-14">
          {/* Left: Logo */}
          <NavLink to="/customer/dashboard" className="text-xl font-bold text-brand">
            Torqe
          </NavLink>

          {/* Center: Nav links (desktop) */}
          <div className="hidden md:flex items-center gap-1">
            {NAV_LINKS.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                className={({ isActive }) =>
                  cn(
                    'px-3 py-2 rounded-md text-sm font-medium transition-colors duration-150',
                    isActive
                      ? 'bg-brand-light text-brand'
                      : 'text-content-secondary hover:text-content-body hover:bg-surface-subtle',
                  )
                }
              >
                {link.label}
              </NavLink>
            ))}
          </div>

          {/* Right: Notification bell, theme toggle, avatar dropdown */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => navigate('/customer/notifications')}
              className="relative p-2 rounded-md text-content-secondary hover:text-content-body hover:bg-surface-subtle transition-colors duration-150"
              aria-label="Notifications"
            >
              <Bell className="h-5 w-5" />
              {unreadCount > 0 && (
                <span className="absolute -top-0.5 -right-0.5 inline-flex items-center justify-center h-5 min-w-5 px-1 rounded-full bg-error text-content-inverse text-xs font-semibold">
                  {unreadCount > 99 ? '99+' : unreadCount}
                </span>
              )}
            </button>

            <ThemeToggle />

            {/* User avatar dropdown */}
            <div className="relative hidden md:block" ref={dropdownRef}>
              <button
                type="button"
                onClick={() => setDropdownOpen(!dropdownOpen)}
                className="flex items-center gap-2 p-1.5 rounded-md hover:bg-surface-subtle transition-colors duration-150"
              >
                <Avatar name={user.full_name} size="sm" />
                <ChevronDown className="h-4 w-4 text-content-muted" />
              </button>

              {dropdownOpen && (
                <div className="absolute right-0 mt-1 w-48 bg-surface border border-border rounded-lg shadow-lg py-1 z-50">
                  <button
                    type="button"
                    onClick={() => {
                      setDropdownOpen(false)
                      navigate('/customer/profile')
                    }}
                    className="w-full flex items-center gap-2 px-4 py-2 text-sm text-content-body hover:bg-surface-subtle transition-colors duration-150"
                  >
                    <User className="h-4 w-4" />
                    Profile
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDropdownOpen(false)
                      handleLogout()
                    }}
                    className="w-full flex items-center gap-2 px-4 py-2 text-sm text-error hover:bg-surface-subtle transition-colors duration-150"
                  >
                    <LogOut className="h-4 w-4" />
                    Logout
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </nav>

      {/* Main content */}
      <main className="max-w-4xl mx-auto px-4 md:px-6 py-6">
        <Outlet />
      </main>

      {/* Mobile bottom tab navigation */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 bg-surface border-t border-border z-40">
        <div className="flex items-center justify-around h-16">
          {MOBILE_TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              className={({ isActive }) =>
                cn(
                  'flex flex-col items-center justify-center gap-0.5 flex-1 h-full',
                  'text-xs transition-colors duration-150',
                  isActive
                    ? 'text-brand'
                    : 'text-content-muted',
                )
              }
            >
              <tab.icon className="h-5 w-5" />
              <span>{tab.label}</span>
            </NavLink>
          ))}
        </div>
      </nav>

      {/* Vehicle Maintenance Agent — floating chat widget (MOD-023B) */}
      {user.kyc_status === 'verified' && <AgentWidget />}
    </div>
  )
}
