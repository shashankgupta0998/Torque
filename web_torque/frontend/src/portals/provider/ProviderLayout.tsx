import { useState, useCallback, useEffect, useRef } from 'react'
import { Outlet, NavLink, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  CalendarCheck,
  Users,
  Wrench,
  FileText,
  MessageSquareQuote,
  UserCircle,
  Menu,
  X,
  Bell,
  LogOut,
  ChevronDown,
} from 'lucide-react'
import { ThemeToggle, Avatar } from '@/design-system'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { useNotificationStore } from '@/stores/notificationStore'

const NAV_ITEMS = [
  { to: '/provider', icon: LayoutDashboard, label: 'Dashboard', end: true },
  { to: '/provider/bookings', icon: CalendarCheck, label: 'Bookings', end: false },
  { to: '/provider/drivers', icon: Users, label: 'Drivers', end: false },
  { to: '/provider/services', icon: Wrench, label: 'Services', end: false },
  { to: '/provider/invoices', icon: FileText, label: 'Invoices', end: false },
  { to: '/provider/quotes', icon: MessageSquareQuote, label: 'Quote Requests', end: false },
  { to: '/provider/profile', icon: UserCircle, label: 'Profile', end: false },
] as const

function SidebarContent({ onNavClick }: { onNavClick?: () => void }) {
  return (
    <div className="flex flex-col h-full">
      <div className="px-5 py-5 border-b border-border">
        <span className="text-xl font-bold text-brand">Torqe</span>
        <span className="ml-1 text-xs font-medium text-content-secondary">Provider</span>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={onNavClick}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium',
                'transition-colors duration-150',
                isActive
                  ? 'bg-brand-light text-brand'
                  : 'text-content-secondary hover:text-content-body hover:bg-surface-subtle',
              )
            }
          >
            <item.icon className="h-5 w-5 shrink-0" />
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

export default function ProviderLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [avatarMenuOpen, setAvatarMenuOpen] = useState(false)
  const avatarMenuRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const { user, clearAuth } = useAuthStore()
  const { unreadCount } = useNotificationStore()

  const closeMobile = useCallback(() => setMobileOpen(false), [])

  const handleLogout = useCallback(() => {
    clearAuth()
    navigate('/login')
  }, [clearAuth, navigate])

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (avatarMenuRef.current && !avatarMenuRef.current.contains(e.target as Node)) {
        setAvatarMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  useEffect(() => {
    if (mobileOpen) {
      document.body.style.overflow = 'hidden'
    } else {
      document.body.style.overflow = ''
    }
    return () => {
      document.body.style.overflow = ''
    }
  }, [mobileOpen])

  return (
    <div className="bg-surface-page min-h-screen flex">
      {/* Desktop sidebar */}
      <aside className="hidden lg:flex lg:flex-col lg:w-60 lg:shrink-0 bg-surface border-r border-border">
        <SidebarContent />
      </aside>

      {/* Mobile drawer overlay */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={closeMobile}
          aria-hidden="true"
        />
      )}

      {/* Mobile drawer */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 w-72 bg-surface border-r border-border',
          'transform transition-transform duration-200 ease-in-out lg:hidden',
          mobileOpen ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="absolute top-3 right-3">
          <button
            type="button"
            onClick={closeMobile}
            className="p-1.5 rounded-md text-content-muted hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <SidebarContent onNavClick={closeMobile} />
      </aside>

      {/* Main area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top navbar */}
        <header className="bg-surface border-b border-border px-4 py-3 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-1.5 rounded-md text-content-secondary hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="text-lg font-semibold text-content-heading lg:hidden">
              Torqe <span className="text-xs font-medium text-content-secondary">Provider</span>
            </h1>
          </div>

          <div className="flex items-center gap-2">
            {/* Notification bell */}
            <button
              type="button"
              className="relative p-2 rounded-md text-content-secondary hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
              aria-label={`Notifications${unreadCount > 0 ? ` (${unreadCount} unread)` : ''}`}
            >
              <Bell className="h-5 w-5" />
              {unreadCount > 0 && (
                <span className="absolute top-1 right-1 flex h-4 w-4 items-center justify-center rounded-full bg-error text-content-inverse text-[10px] font-bold">
                  {unreadCount > 9 ? '9+' : unreadCount}
                </span>
              )}
            </button>

            <ThemeToggle />

            {/* Avatar dropdown */}
            <div className="relative" ref={avatarMenuRef}>
              <button
                type="button"
                onClick={() => setAvatarMenuOpen((prev) => !prev)}
                className="flex items-center gap-2 p-1.5 rounded-md hover:bg-surface-subtle transition-colors duration-150"
              >
                <Avatar name={user?.full_name ?? 'Provider'} size="sm" />
                <span className="hidden md:block text-sm font-medium text-content-body max-w-[120px] truncate">
                  {user?.full_name ?? 'Provider'}
                </span>
                <ChevronDown className="hidden md:block h-4 w-4 text-content-muted" />
              </button>

              {avatarMenuOpen && (
                <div className="absolute right-0 mt-1 w-48 bg-surface border border-border rounded-lg shadow-lg py-1 z-50">
                  <div className="px-4 py-2 border-b border-border">
                    <p className="text-sm font-medium text-content-heading truncate">
                      {user?.full_name}
                    </p>
                    <p className="text-xs text-content-muted truncate">{user?.phone}</p>
                  </div>
                  <NavLink
                    to="/provider/profile"
                    onClick={() => setAvatarMenuOpen(false)}
                    className="flex items-center gap-2 px-4 py-2 text-sm text-content-body hover:bg-surface-subtle transition-colors duration-150"
                  >
                    <UserCircle className="h-4 w-4" />
                    Profile
                  </NavLink>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="w-full flex items-center gap-2 px-4 py-2 text-sm text-error hover:bg-surface-subtle transition-colors duration-150"
                  >
                    <LogOut className="h-4 w-4" />
                    Logout
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Page content */}
        <main className="flex-1 p-4 md:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
