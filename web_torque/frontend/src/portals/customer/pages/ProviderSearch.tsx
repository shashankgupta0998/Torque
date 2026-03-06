/**
 * ProviderSearch — MOD-022 AI Search integrated.
 *
 * Replaces old filter-chip search with AI-powered natural language search.
 * Flow:  idle → (vehicle pick / vehicle hint) → searching → results
 *
 * Falls back to classic GET /providers when AI search is unavailable.
 */

import { useState, useCallback, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Search as SearchIcon, MapPin, Star, Filter } from 'lucide-react'
import { Button, Card, Select, Skeleton, EmptyState, Badge } from '@/design-system'
import {
  searchProviders,
  aiSearchProviders,
  type SearchProvidersParams,
  type AISearchResponse,
} from '@/services/providers'
import { getVehicles, type Vehicle } from '@/services/customers'
import { useAuthStore } from '@/stores/authStore'

// AI search sub-components
import AISearchBar from '../components/discovery/AISearchBar'
import VehiclePickerModal from '../components/discovery/VehiclePickerModal'
import VehicleHintInput from '../components/discovery/VehicleHintInput'
import AnalysingLoader from '../components/discovery/AnalysingLoader'
import WhyTheseResults from '../components/discovery/WhyTheseResults'
import AIProviderCard from '../components/discovery/AIProviderCard'
import AddVehicleNudge from '../components/discovery/AddVehicleNudge'

// ── Constants for classic fallback search ─────────────────────────────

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

// ── Phase state machine ───────────────────────────────────────────────

type Phase =
  | 'idle'            // initial — show search bar + classic results
  | 'vehicle_pick'    // multi-vehicle: show picker modal
  | 'vehicle_hint'    // no vehicle: show text input for hint
  | 'searching'       // AI search in flight
  | 'results'         // AI results displayed

export default function ProviderSearch() {
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)

  // ── AI search state ───────────────────────────────────────────────
  const [phase, setPhase] = useState<Phase>('idle')
  const [pendingQuery, setPendingQuery] = useState('')
  const [aiResponse, setAiResponse] = useState<AISearchResponse | null>(null)
  const [aiError, setAiError] = useState<string | null>(null)
  const [selectedVehicle, setSelectedVehicle] = useState<Vehicle | null>(null)
  const [vehicleHint, setVehicleHint] = useState('')

  // ── Classic search state (fallback / initial) ─────────────────────
  const [searchText, setSearchText] = useState('')
  const [city, setCity] = useState('')
  const [serviceType, setServiceType] = useState('')
  const [showFilters, setShowFilters] = useState(false)
  const [page, setPage] = useState(1)

  // ── Fetch vehicles ────────────────────────────────────────────────
  const { data: vehicles = [] } = useQuery({
    queryKey: ['customer-vehicles'],
    queryFn: getVehicles,
    staleTime: 5 * 60_000,
  })

  // ── Classic provider search ───────────────────────────────────────
  const params: SearchProvidersParams = {
    city: city || 'Bangalore',
    service_type: serviceType || undefined,
    page,
    limit: 12,
  }

  const { data: classicData, isLoading: classicLoading } = useQuery({
    queryKey: ['providers', params],
    queryFn: () => searchProviders(params),
    enabled: phase === 'idle', // only run when not in AI mode
  })

  const providers = classicData?.items ?? []
  const totalPages = classicData?.pages ?? 1

  // ── AI search trigger ─────────────────────────────────────────────

  const handleAISearch = useCallback(
    (query: string) => {
      setPendingQuery(query)
      setAiResponse(null)
      setAiError(null)
      setSelectedVehicle(null)
      setVehicleHint('')

      if (vehicles.length === 0) {
        // No vehicles — ask for hint
        setPhase('vehicle_hint')
      } else if (vehicles.length === 1) {
        // Single vehicle — auto-select
        setSelectedVehicle(vehicles[0])
        setPhase('searching')
      } else {
        // Multi-vehicle — show picker
        setPhase('vehicle_pick')
      }
    },
    [vehicles],
  )

  // When vehicle is picked, start searching
  const handleVehiclePicked = useCallback((vehicle: Vehicle) => {
    setSelectedVehicle(vehicle)
    setPhase('searching')
  }, [])

  // When vehicle hint is submitted, start searching
  const handleVehicleHintSubmit = useCallback((hint: string) => {
    setVehicleHint(hint)
    setPhase('searching')
  }, [])

  // Skip vehicle hint — search without vehicle context
  const handleSkipVehicle = useCallback(() => {
    setPhase('searching')
  }, [])

  // ── Execute AI search when phase = searching ──────────────────────

  useEffect(() => {
    if (phase !== 'searching') return

    let cancelled = false

    ;(async () => {
      try {
        const result = await aiSearchProviders({
          query: pendingQuery,
          vehicle_id: selectedVehicle?.id ?? null,
          vehicle_hint: vehicleHint || null,
          city: city || 'Bangalore',
        })
        if (!cancelled) {
          setAiResponse(result)
          setPhase('results')
        }
      } catch (err: any) {
        if (!cancelled) {
          setAiError(err?.response?.data?.detail ?? 'AI search failed. Showing standard results.')
          setPhase('idle')
        }
      }
    })()

    return () => {
      cancelled = true
    }
  }, [phase, pendingQuery, selectedVehicle, vehicleHint, city])

  // ── Reset to classic search ───────────────────────────────────────

  const handleReset = useCallback(() => {
    setPhase('idle')
    setPendingQuery('')
    setAiResponse(null)
    setAiError(null)
    setSelectedVehicle(null)
    setVehicleHint('')
  }, [])

  // ── Render ────────────────────────────────────────────────────────

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-content-heading">Find a Provider</h1>

      {/* ── AI Search Bar (replaces old search) ─────────────────────── */}
      <AISearchBar
        onSearch={handleAISearch}
        isLoading={phase === 'searching'}
        initialQuery={pendingQuery}
      />

      {/* ── Add Vehicle Nudge ────────────────────────────────────────── */}
      {vehicles.length === 0 && phase === 'idle' && <AddVehicleNudge />}

      {/* ── Vehicle Picker Modal ─────────────────────────────────────── */}
      <VehiclePickerModal
        vehicles={vehicles}
        open={phase === 'vehicle_pick'}
        onSelect={handleVehiclePicked}
        onClose={() => setPhase('idle')}
      />

      {/* ── Vehicle Hint Input ───────────────────────────────────────── */}
      {phase === 'vehicle_hint' && (
        <VehicleHintInput
          onSubmit={handleVehicleHintSubmit}
          onCancel={handleSkipVehicle}
        />
      )}

      {/* ── AI Error banner ──────────────────────────────────────────── */}
      {aiError && (
        <div className="rounded-lg border border-danger-subtle bg-danger-subtle/30 p-3 text-sm text-danger">
          {aiError}
        </div>
      )}

      {/* ── Analysing Loader ─────────────────────────────────────────── */}
      {phase === 'searching' && <AnalysingLoader />}

      {/* ── AI Search Results ────────────────────────────────────────── */}
      {phase === 'results' && aiResponse && (
        <div className="space-y-4">
          {/* Reasoning accordion */}
          {aiResponse.show_reasoning && aiResponse.reasoning && (
            <WhyTheseResults reasoning={aiResponse.reasoning} />
          )}

          {/* Fallback banner */}
          {aiResponse.fallback_used && (
            <div className="rounded-lg border border-warning-subtle bg-warning-subtle/30 p-3 text-sm text-warning-dark">
              We couldn't find a specific match, so here are top-rated providers in your area.
            </div>
          )}

          {/* AI provider cards */}
          {aiResponse.providers.length > 0 ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {aiResponse.providers.map((p) => (
                <AIProviderCard key={p.id} provider={p} />
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<SearchIcon className="h-7 w-7 text-content-muted" />}
              title="No matching providers"
              description="Try a different description or check another city."
            />
          )}

          {/* Back to browse */}
          <div className="flex justify-center pt-2">
            <Button variant="ghost" size="sm" onClick={handleReset}>
              ← Back to all providers
            </Button>
          </div>
        </div>
      )}

      {/* ── Classic search (shown in idle phase) ─────────────────────── */}
      {phase === 'idle' && (
        <>
          {/* Filter toggle */}
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowFilters(!showFilters)}
            >
              <Filter className="h-4 w-4 mr-1" />
              Filters
            </Button>
            <span className="text-xs text-content-muted">
              Or use the search bar above to describe your issue
            </span>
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

          {/* Classic Results */}
          {classicLoading ? (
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
        </>
      )}
    </div>
  )
}
