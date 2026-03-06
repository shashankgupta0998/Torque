import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Search as SearchIcon, MapPin, Star, Filter } from 'lucide-react'
import { Button, Card, Select, Skeleton, EmptyState, Badge } from '@/design-system'
import { searchProviders, type SearchProvidersParams } from '@/services/providers'

const CITY_OPTIONS = [
  { value: '', label: 'All Cities' },
  { value: 'Bangalore', label: 'Bangalore' },
  { value: 'Mumbai', label: 'Mumbai' },
  { value: 'Delhi', label: 'Delhi' },
  { value: 'Chennai', label: 'Chennai' },
  { value: 'Hyderabad', label: 'Hyderabad' },
  { value: 'Pune', label: 'Pune' },
  { value: 'Kolkata', label: 'Kolkata' },
]

const SERVICE_TYPE_OPTIONS = [
  { value: '', label: 'All Services' },
  { value: 'oil_change', label: 'Oil Change' },
  { value: 'general_service', label: 'General Service' },
  { value: 'brake_service', label: 'Brake Service' },
  { value: 'tyre_service', label: 'Tyre Service' },
  { value: 'ac_service', label: 'AC Service' },
  { value: 'body_work', label: 'Body Work' },
  { value: 'electrical', label: 'Electrical' },
]

export default function ProviderSearch() {
  const navigate = useNavigate()
  const [searchText, setSearchText] = useState('')
  const [city, setCity] = useState('')
  const [serviceType, setServiceType] = useState('')
  const [showFilters, setShowFilters] = useState(false)
  const [page, setPage] = useState(1)

  const params: SearchProvidersParams = {
    city: city || 'Bangalore',
    service_type: serviceType || undefined,
    page,
    limit: 12,
  }

  const { data, isLoading } = useQuery({
    queryKey: ['providers', params],
    queryFn: () => searchProviders(params),
  })

  const providers = data?.items ?? []
  const totalPages = data?.pages ?? 1

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-content-heading">Find a Provider</h1>

      {/* Search bar */}
      <div className="flex gap-2">
        <div className="relative flex-1">
          <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-content-muted" />
          <input
            type="text"
            placeholder="Search providers..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            className="w-full pl-10 pr-3 py-2 rounded-md text-sm bg-surface-input text-content-body border border-border placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-brand focus:border-brand transition-colors duration-150"
          />
        </div>
        <Button
          variant="secondary"
          size="md"
          onClick={() => setShowFilters(!showFilters)}
        >
          <Filter className="h-4 w-4" />
        </Button>
      </div>

      {/* Filters */}
      {showFilters && (
        <Card className="p-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Select
              label="City"
              options={CITY_OPTIONS}
              value={city}
              onChange={(e) => {
                setCity(e.target.value)
                setPage(1)
              }}
            />
            <Select
              label="Service Type"
              options={SERVICE_TYPE_OPTIONS}
              value={serviceType}
              onChange={(e) => {
                setServiceType(e.target.value)
                setPage(1)
              }}
            />
          </div>
        </Card>
      )}

      {/* Results */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="bg-surface border border-border rounded-lg p-4">
              <Skeleton variant="text" lines={4} />
            </div>
          ))}
        </div>
      ) : providers.length === 0 ? (
        <EmptyState
          icon={<SearchIcon className="h-7 w-7 text-content-muted" />}
          title="No providers found"
          description="Try adjusting your search filters or selecting a different city."
        />
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {providers
              .filter((p) =>
                searchText
                  ? p.business_name.toLowerCase().includes(searchText.toLowerCase())
                  : true,
              )
              .map((provider) => (
                <Card
                  key={provider.id}
                  interactive
                  className="p-4 cursor-pointer"
                  onClick={() => navigate(`/customer/providers/${provider.id}`)}
                >
                  <div className="space-y-3">
                    <div>
                      <p className="text-sm font-semibold text-content-heading truncate">
                        {provider.business_name}
                      </p>
                      <div className="flex items-center gap-1 mt-1">
                        <MapPin className="h-3.5 w-3.5 text-content-muted" />
                        <span className="text-xs text-content-secondary">{provider.city}</span>
                        {provider.distance_km != null && (
                          <span className="text-xs text-content-muted">
                            &middot; {provider.distance_km.toFixed(1)} km
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <div className="flex items-center gap-1">
                        <Star className="h-4 w-4 fill-warning text-warning" />
                        <span className="text-sm font-medium text-content-heading">
                          {provider.rating_score
                            ? parseFloat(provider.rating_score).toFixed(1)
                            : 'New'}
                        </span>
                      </div>
                      <span className="text-xs text-content-muted">
                        ({provider.review_count} reviews)
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-1">
                      {provider.pickup_enabled && (
                        <Badge variant="success">Pickup Available</Badge>
                      )}
                      <Badge variant="default">{provider.bay_count} bays</Badge>
                    </div>
                  </div>
                </Card>
              ))}
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 pt-4">
              <Button
                variant="ghost"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </Button>
              <span className="text-sm text-content-secondary">
                Page {page} of {totalPages}
              </span>
              <Button
                variant="ghost"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
