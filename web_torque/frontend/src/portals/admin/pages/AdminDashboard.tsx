import {
  Building2,
  Users,
  CalendarCheck,
  IndianRupee,
  TrendingUp,
  Star,
  AlertTriangle,
  XCircle,
} from 'lucide-react'
import { Card } from '@/design-system'

const KPI_CARDS = [
  { label: 'Active Providers', icon: Building2, value: '0' },
  { label: 'Active Customers', icon: Users, value: '0' },
  { label: 'Total Bookings', icon: CalendarCheck, value: '0' },
  { label: 'Platform Revenue', icon: IndianRupee, value: '\u20B90' },
  { label: 'Completion Rate', icon: TrendingUp, value: '0%' },
  { label: 'Avg Rating', icon: Star, value: '4.5' },
  { label: 'Open Disputes', icon: AlertTriangle, value: '0' },
  { label: 'Failed Jobs', icon: XCircle, value: '0' },
]

export default function AdminDashboard() {
  return (
    <div>
      <h1 className="text-2xl font-semibold text-content-heading mb-6">Dashboard</h1>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        {KPI_CARDS.map((kpi) => (
          <Card key={kpi.label} className="p-4">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-lg bg-brand-light flex items-center justify-center shrink-0">
                <kpi.icon className="h-5 w-5 text-brand" />
              </div>
              <div className="min-w-0">
                <p className="text-xs text-content-secondary truncate">{kpi.label}</p>
                <p className="text-lg font-semibold text-content-heading truncate">{kpi.value}</p>
              </div>
            </div>
          </Card>
        ))}
      </div>

      {/* Placeholder charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
        <Card className="p-6">
          <h2 className="text-sm font-semibold text-content-heading mb-4">Bookings Last 30 Days</h2>
          <div className="h-64 flex items-center justify-center text-content-muted text-sm">
            No booking data yet
          </div>
        </Card>
        <Card className="p-6">
          <h2 className="text-sm font-semibold text-content-heading mb-4">Revenue Trend</h2>
          <div className="h-64 flex items-center justify-center text-content-muted text-sm">
            No revenue data yet
          </div>
        </Card>
      </div>

      <Card className="p-6">
        <h2 className="text-sm font-semibold text-content-heading mb-4">Bookings by Status</h2>
        <div className="h-64 flex items-center justify-center text-content-muted text-sm">
          No booking data available
        </div>
      </Card>
    </div>
  )
}
