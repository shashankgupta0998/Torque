import { lazy, Suspense } from 'react'
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  Outlet,
} from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Skeleton } from '@/design-system'
import { useAuthStore } from '@/stores/authStore'

// ---------------------------------------------------------------------------
// Query client
// ---------------------------------------------------------------------------
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 30_000, refetchOnWindowFocus: false },
  },
})

// ---------------------------------------------------------------------------
// Lazy-loaded pages
// ---------------------------------------------------------------------------
const Login = lazy(() => import('@/pages/Login'))
const Register = lazy(() => import('@/pages/Register'))
const NotFound = lazy(() => import('@/pages/NotFound'))

// Customer
const CustomerLayout = lazy(
  () => import('@/portals/customer/CustomerLayout')
)
const CustomerDashboard = lazy(
  () => import('@/portals/customer/pages/Dashboard')
)
const KYCPage = lazy(() => import('@/portals/customer/pages/KYCPage'))
const BookingList = lazy(
  () => import('@/portals/customer/pages/BookingList')
)
const BookingDetail = lazy(
  () => import('@/portals/customer/pages/BookingDetail')
)
const BookingFlow = lazy(
  () => import('@/portals/customer/pages/BookingFlow')
)
const VehicleList = lazy(
  () => import('@/portals/customer/pages/VehicleList')
)
const MaintenancePanel = lazy(
  () => import('@/portals/customer/pages/MaintenancePanel')
)
const ProviderSearch = lazy(
  () => import('@/portals/customer/pages/ProviderSearch')
)
const ProviderDetail = lazy(
  () => import('@/portals/customer/pages/ProviderDetail')
)
const QuoteRequests = lazy(
  () => import('@/portals/customer/pages/QuoteRequests')
)
const CustomerProfile = lazy(
  () => import('@/portals/customer/pages/Profile')
)
const NotificationsPage = lazy(
  () => import('@/portals/customer/pages/NotificationsPage')
)

// Provider
const ProviderLayout = lazy(
  () => import('@/portals/provider/ProviderLayout')
)
const ProviderDashboard = lazy(
  () => import('@/portals/provider/pages/Dashboard')
)
const BookingQueue = lazy(
  () => import('@/portals/provider/pages/BookingQueue')
)
const DriverManagement = lazy(
  () => import('@/portals/provider/pages/DriverManagement')
)
const ServiceManagement = lazy(
  () => import('@/portals/provider/pages/ServiceManagement')
)
const InvoiceList = lazy(
  () => import('@/portals/provider/pages/InvoiceList')
)
const QuoteManagement = lazy(
  () => import('@/portals/provider/pages/QuoteManagement')
)
const ProviderProfile = lazy(
  () => import('@/portals/provider/pages/ProviderProfile')
)

// Driver
const DriverLayout = lazy(() => import('@/portals/driver/DriverLayout'))
const TaskList = lazy(() => import('@/portals/driver/pages/TaskList'))
const TaskDetail = lazy(() => import('@/portals/driver/pages/TaskDetail'))
const DriverKYC = lazy(() => import('@/portals/driver/pages/DriverKYC'))
const DriverProfile = lazy(
  () => import('@/portals/driver/pages/DriverProfile')
)

// Admin
const AdminLayout = lazy(() => import('@/portals/admin/AdminLayout'))
const AdminDashboard = lazy(
  () => import('@/portals/admin/pages/AdminDashboard')
)
const ProviderManagement = lazy(
  () => import('@/portals/admin/pages/ProviderManagement')
)
const BookingManagement = lazy(
  () => import('@/portals/admin/pages/BookingManagement')
)
const InvoiceManagement = lazy(
  () => import('@/portals/admin/pages/InvoiceManagement')
)
const KYCReviews = lazy(() => import('@/portals/admin/pages/KYCReviews'))
const DisputeManagement = lazy(
  () => import('@/portals/admin/pages/DisputeManagement')
)
const PlatformConfig = lazy(
  () => import('@/portals/admin/pages/PlatformConfig')
)
const AuditLogs = lazy(() => import('@/portals/admin/pages/AuditLogs'))
const ReconciliationAlerts = lazy(
  () => import('@/portals/admin/pages/ReconciliationAlerts')
)
const ScrapeQueue = lazy(
  () => import('@/portals/admin/pages/ScrapeQueue')
)

// ---------------------------------------------------------------------------
// Auth guards
// ---------------------------------------------------------------------------
function RequireAuth() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  if (!isAuthenticated) return <Navigate to="/login" replace />
  return <Outlet />
}

function RequireRole({ roles }: { roles: string[] }) {
  const user = useAuthStore((s) => s.user)
  if (!user || !roles.includes(user.role)) return <Navigate to="/login" replace />
  return <Outlet />
}

function GuestOnly() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const user = useAuthStore((s) => s.user)
  if (isAuthenticated && user) {
    const role = user.role
    if (role === 'admin') return <Navigate to="/admin" replace />
    if (role === 'driver') return <Navigate to="/driver" replace />
    if (
      role === 'provider_owner' ||
      role === 'provider_pricing_manager' ||
      role === 'provider_operations_manager'
    )
      return <Navigate to="/provider" replace />
    return <Navigate to="/customer" replace />
  }
  return <Outlet />
}

// ---------------------------------------------------------------------------
// Loading fallback
// ---------------------------------------------------------------------------
function PageLoader() {
  return (
    <div className="min-h-screen bg-surface-page flex items-center justify-center">
      <div className="w-full max-w-md space-y-4 px-4">
        <Skeleton variant="text" lines={1} className="h-8 w-48 mx-auto" />
        <Skeleton variant="card" />
        <Skeleton variant="card" />
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// App
// ---------------------------------------------------------------------------
export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Suspense fallback={<PageLoader />}>
          <Routes>
            {/* Public / guest routes */}
            <Route element={<GuestOnly />}>
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
            </Route>

            {/* Customer portal */}
            <Route element={<RequireAuth />}>
              <Route
                element={
                  <RequireRole
                    roles={['customer']}
                  />
                }
              >
                <Route path="/customer" element={<CustomerLayout />}>
                  <Route index element={<CustomerDashboard />} />
                  <Route path="dashboard" element={<CustomerDashboard />} />
                  <Route path="kyc" element={<KYCPage />} />
                  <Route path="bookings" element={<BookingList />} />
                  <Route path="bookings/:id" element={<BookingDetail />} />
                  <Route
                    path="bookings/new/:providerId"
                    element={<BookingFlow />}
                  />
                  <Route path="vehicles" element={<VehicleList />} />
                  <Route path="maintenance" element={<MaintenancePanel />} />
                  <Route path="search" element={<ProviderSearch />} />
                  <Route
                    path="providers/:id"
                    element={<ProviderDetail />}
                  />
                  <Route path="quotes" element={<QuoteRequests />} />
                  <Route path="profile" element={<CustomerProfile />} />
                  <Route
                    path="notifications"
                    element={<NotificationsPage />}
                  />
                </Route>
              </Route>
            </Route>

            {/* Provider portal */}
            <Route element={<RequireAuth />}>
              <Route
                element={
                  <RequireRole
                    roles={[
                      'provider_owner',
                      'provider_pricing_manager',
                      'provider_operations_manager',
                    ]}
                  />
                }
              >
                <Route path="/provider" element={<ProviderLayout />}>
                  <Route index element={<ProviderDashboard />} />
                  <Route path="bookings" element={<BookingQueue />} />
                  <Route path="drivers" element={<DriverManagement />} />
                  <Route path="services" element={<ServiceManagement />} />
                  <Route path="invoices" element={<InvoiceList />} />
                  <Route path="quotes" element={<QuoteManagement />} />
                  <Route path="profile" element={<ProviderProfile />} />
                </Route>
              </Route>
            </Route>

            {/* Driver portal */}
            <Route element={<RequireAuth />}>
              <Route element={<RequireRole roles={['driver']} />}>
                <Route path="/driver" element={<DriverLayout />}>
                  <Route index element={<TaskList />} />
                  <Route path="tasks" element={<TaskList />} />
                  <Route path="tasks/:id" element={<TaskDetail />} />
                  <Route path="kyc" element={<DriverKYC />} />
                  <Route path="profile" element={<DriverProfile />} />
                </Route>
              </Route>
            </Route>

            {/* Admin portal */}
            <Route element={<RequireAuth />}>
              <Route element={<RequireRole roles={['admin']} />}>
                <Route path="/admin" element={<AdminLayout />}>
                  <Route index element={<AdminDashboard />} />
                  <Route
                    path="providers"
                    element={<ProviderManagement />}
                  />
                  <Route
                    path="bookings"
                    element={<BookingManagement />}
                  />
                  <Route
                    path="invoices"
                    element={<InvoiceManagement />}
                  />
                  <Route path="kyc" element={<KYCReviews />} />
                  <Route
                    path="disputes"
                    element={<DisputeManagement />}
                  />
                  <Route path="config" element={<PlatformConfig />} />
                  <Route path="logs" element={<AuditLogs />} />
                  <Route
                    path="reconciliation"
                    element={<ReconciliationAlerts />}
                  />
                  <Route
                    path="scrape-queue"
                    element={<ScrapeQueue />}
                  />
                </Route>
              </Route>
            </Route>

            {/* Root redirect */}
            <Route path="/" element={<Navigate to="/login" replace />} />

            {/* 404 */}
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
