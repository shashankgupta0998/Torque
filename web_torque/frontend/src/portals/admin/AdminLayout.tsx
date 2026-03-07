import { useState } from 'react'
import { Outlet, NavLink, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  Building2,
  CalendarCheck,
  FileText,
  ShieldCheck,
  AlertTriangle,
  Settings,
  ScrollText,
  Scale,
  Car,
  Menu,
  X,
  LogOut,
} from 'lucide-react'
import { ThemeToggle } from '@/design-system'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'

const NAV_ITEMS = [
  { to: '/admin', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/admin/providers', label: 'Providers', icon: Building2 },
  { to: '/admin/bookings', label: 'Bookings', icon: CalendarCheck },
  { to: '/admin/invoices', label: 'Invoices', icon: FileText },
  { to: '/admin/kyc', label: 'KYC Reviews', icon: ShieldCheck },
  { to: '/admin/disputes', label: 'Disputes', icon: AlertTriangle },
  { to: '/admin/config', label: 'Config', icon: Settings },
  { to: '/admin/logs', label: 'Audit Logs', icon: ScrollText },
  { to: '/admin/reconciliation', label: 'Reconciliation', icon: Scale },
  { to: '/admin/scrape-queue', label: 'Vehicle Data Review', icon: Car },
] as const

function SidebarContent({ onItemClick, onLogout }: { onItemClick?: () => void; onLogout: () => void }) {
  return (
    <div className="flex flex-col h-full">
      <nav className="flex flex-col gap-1 px-3 py-4 flex-1">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={'end' in item ? item.end : undefined}
            onClick={onItemClick}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors duration-150',
                isActive
                  ? 'bg-brand-light text-brand'
                  : 'text-content-secondary hover:bg-surface-subtle hover:text-content-heading'
              )
            }
          >
            <item.icon className="h-4.5 w-4.5 shrink-0" />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="px-3 py-4 border-t border-border">
        <button
          type="button"
          onClick={onLogout}
          className="flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium text-error hover:bg-surface-subtle transition-colors duration-150 w-full"
        >
          <LogOut className="h-4.5 w-4.5 shrink-0" />
          <span>Logout</span>
        </button>
      </div>
    </div>
  )
}

export default function AdminLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const clearAuth = useAuthStore((s) => s.clearAuth)
  const navigate = useNavigate()

  const handleLogout = () => {
    clearAuth()
    navigate('/login', { replace: true })
  }

  return (
    <div className="bg-surface-page min-h-screen lg:flex">
      {/* Mobile sidebar overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar - mobile drawer, desktop fixed */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 w-[260px] bg-surface border-r border-border flex flex-col',
          'transform transition-transform duration-200 lg:translate-x-0 lg:z-auto lg:shrink-0 lg:sticky lg:top-0 lg:h-screen',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        )}
      >
        <div className="flex items-center justify-between px-4 py-4 border-b border-border lg:justify-start">
          <span className="text-lg font-semibold text-content-heading">Torqe Admin</span>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="p-1 rounded-md text-content-muted hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150 lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <SidebarContent onItemClick={() => setSidebarOpen(false)} onLogout={handleLogout} />
      </aside>

      {/* Main content area */}
      <div className="flex flex-col min-h-screen flex-1 min-w-0">
        {/* Top bar */}
        <header className="bg-surface border-b border-border px-4 py-3 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="p-1.5 rounded-md text-content-secondary hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150 lg:hidden"
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-lg font-semibold text-content-heading lg:hidden">
              Torqe Admin
            </span>
          </div>
          <ThemeToggle />
        </header>

        {/* Page content */}
        <main className="flex-1 overflow-auto p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
