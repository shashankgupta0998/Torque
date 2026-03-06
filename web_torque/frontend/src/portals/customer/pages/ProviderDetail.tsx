import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  MapPin,
  Star,
  Clock,
  Wrench,
  ChevronRight,
} from 'lucide-react'
import {
  Button,
  Card,
  Skeleton,
  Badge,
  StarRating,
  EmptyState,
} from '@/design-system'
import {
  getProvider,
  getProviderServices,
  getProviderReviews,
} from '@/services/providers'
import { getBookingSlots } from '@/services/bookings'
import { format, addDays } from 'date-fns'

function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  return num.toLocaleString('en-IN')
}

export default function ProviderDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const providerId = parseInt(id!, 10)

  const [selectedDate, setSelectedDate] = useState(
    format(new Date(), 'yyyy-MM-dd'),
  )
  const [reviewPage, setReviewPage] = useState(1)
  const reviewsPerPage = 5

  const { data: provider, isLoading: loadingProvider } = useQuery({
    queryKey: ['provider', providerId],
    queryFn: () => getProvider(providerId),
    enabled: !isNaN(providerId),
  })

  const { data: services, isLoading: loadingServices } = useQuery({
    queryKey: ['provider-services', providerId],
    queryFn: () => getProviderServices(providerId),
    enabled: !isNaN(providerId),
  })

  const { data: slots, isLoading: loadingSlots } = useQuery({
    queryKey: ['provider-slots', providerId, selectedDate],
    queryFn: () => getBookingSlots(providerId, selectedDate),
    enabled: !isNaN(providerId),
  })

  const { data: reviews, isLoading: loadingReviews } = useQuery({
    queryKey: ['provider-reviews', providerId],
    queryFn: () => getProviderReviews(providerId),
    enabled: !isNaN(providerId),
  })

  const isLoading = loadingProvider

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="bg-surface border border-border rounded-lg p-6">
          <Skeleton variant="text" lines={4} />
        </div>
        <div className="bg-surface border border-border rounded-lg p-6">
          <Skeleton variant="text" lines={6} />
        </div>
      </div>
    )
  }

  if (!provider) {
    return (
      <div className="text-center py-12">
        <p className="text-content-secondary">Provider not found.</p>
        <Button variant="ghost" onClick={() => navigate('/customer/search')} className="mt-4">
          Back to Search
        </Button>
      </div>
    )
  }

  // Generate next 7 days for date picker
  const datePicker = Array.from({ length: 7 }, (_, i) => {
    const date = addDays(new Date(), i)
    return {
      value: format(date, 'yyyy-MM-dd'),
      label: format(date, 'EEE, dd MMM'),
    }
  })

  // Paginate reviews
  const totalReviewPages = reviews ? Math.ceil(reviews.length / reviewsPerPage) : 0
  const paginatedReviews = reviews?.slice(
    (reviewPage - 1) * reviewsPerPage,
    reviewPage * reviewsPerPage,
  )

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => navigate('/customer/search')}
          className="p-2 rounded-md hover:bg-surface-subtle transition-colors duration-150"
          aria-label="Go back"
        >
          <ArrowLeft className="h-5 w-5 text-content-secondary" />
        </button>
        <div className="flex-1">
          <h1 className="text-xl font-bold text-content-heading">
            {provider.business_name}
          </h1>
          <div className="flex items-center gap-2 mt-0.5">
            <MapPin className="h-3.5 w-3.5 text-content-muted" />
            <span className="text-sm text-content-secondary">{provider.city}</span>
          </div>
        </div>
      </div>

      {/* Rating and info */}
      <Card className="p-4 md:p-6">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <Star className="h-5 w-5 fill-warning text-warning" />
            <span className="text-lg font-bold text-content-heading">
              {provider.rating_score
                ? parseFloat(provider.rating_score).toFixed(1)
                : 'New'}
            </span>
            <span className="text-sm text-content-muted">
              ({provider.review_count} reviews)
            </span>
          </div>
          {provider.pickup_enabled && (
            <Badge variant="success">Pickup Available</Badge>
          )}
          <Badge variant="default">{provider.bay_count} service bays</Badge>
        </div>
        {provider.description && (
          <p className="mt-3 text-sm text-content-body">{provider.description}</p>
        )}
      </Card>

      {/* Services */}
      <div>
        <h2 className="text-lg font-semibold text-content-heading mb-3">Services</h2>
        {loadingServices ? (
          <Skeleton variant="card" />
        ) : !services?.length ? (
          <p className="text-sm text-content-muted">No services listed.</p>
        ) : (
          <div className="space-y-2">
            {services.filter((s) => s.is_active).map((service) => (
              <Card key={service.id} className="p-3 flex items-center justify-between">
                <div className="flex items-center gap-3 min-w-0">
                  <Wrench className="h-4 w-4 text-content-muted shrink-0" />
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-content-heading truncate">
                      {service.name}
                    </p>
                    {service.description && (
                      <p className="text-xs text-content-muted truncate">
                        {service.description}
                      </p>
                    )}
                    <div className="flex items-center gap-2 mt-0.5">
                      <Clock className="h-3 w-3 text-content-muted" />
                      <span className="text-xs text-content-muted">
                        ~{service.estimated_duration_minutes} min
                      </span>
                    </div>
                  </div>
                </div>
                <span className="text-sm font-semibold text-content-heading shrink-0">
                  &#8377;{formatINR(service.price)}
                </span>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* Available Slots */}
      <div>
        <h2 className="text-lg font-semibold text-content-heading mb-3">
          Available Time Slots
        </h2>

        {/* Date picker */}
        <div className="flex gap-2 overflow-x-auto pb-2 mb-3">
          {datePicker.map((d) => (
            <button
              key={d.value}
              type="button"
              onClick={() => setSelectedDate(d.value)}
              className={`px-3 py-2 rounded-md text-sm font-medium whitespace-nowrap transition-colors duration-150 ${
                selectedDate === d.value
                  ? 'bg-brand text-content-inverse'
                  : 'bg-surface-subtle text-content-secondary hover:bg-border'
              }`}
            >
              {d.label}
            </button>
          ))}
        </div>

        {/* Slot grid */}
        {loadingSlots ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {[1, 2, 3, 4, 5, 6].map((i) => (
              <div key={i} className="bg-surface-subtle animate-pulse rounded-md h-10" />
            ))}
          </div>
        ) : !slots?.length ? (
          <p className="text-sm text-content-muted">No available slots on this date.</p>
        ) : (
          <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-2">
            {slots.map((slot) => (
              <div
                key={slot.time}
                className={`px-3 py-2 rounded-md text-sm text-center font-medium transition-colors duration-150 ${
                  slot.available
                    ? 'bg-success-bg text-success cursor-pointer hover:ring-2 hover:ring-success'
                    : 'bg-surface-subtle text-content-disabled cursor-not-allowed'
                }`}
              >
                {slot.time}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Reviews */}
      <div>
        <h2 className="text-lg font-semibold text-content-heading mb-3">
          Reviews ({provider.review_count})
        </h2>

        {loadingReviews ? (
          <Skeleton variant="card" />
        ) : !paginatedReviews?.length ? (
          <EmptyState
            title="No reviews yet"
            description="Be the first to review this provider."
          />
        ) : (
          <div className="space-y-3">
            {paginatedReviews.map((review) => (
              <Card key={review.id} className="p-4">
                <div className="flex items-start justify-between mb-2">
                  <div>
                    <p className="text-sm font-medium text-content-heading">
                      {review.reviewer?.full_name || 'Customer'}
                    </p>
                    <p className="text-xs text-content-muted">
                      {format(new Date(review.created_at), 'dd MMM yyyy')}
                    </p>
                  </div>
                  <StarRating value={review.rating} readonly size="sm" />
                </div>
                <p className="text-sm text-content-body">{review.comment}</p>
              </Card>
            ))}

            {totalReviewPages > 1 && (
              <div className="flex items-center justify-center gap-2 pt-2">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={reviewPage <= 1}
                  onClick={() => setReviewPage((p) => p - 1)}
                >
                  Previous
                </Button>
                <span className="text-sm text-content-secondary">
                  {reviewPage} / {totalReviewPages}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={reviewPage >= totalReviewPages}
                  onClick={() => setReviewPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Book Now CTA */}
      <div className="sticky bottom-0 md:static bg-surface-page py-4">
        <Button
          variant="primary"
          size="lg"
          className="w-full"
          onClick={() =>
            navigate(`/customer/book/${providerId}`)
          }
        >
          Book Now
          <ChevronRight className="h-4 w-4 ml-1" />
        </Button>
      </div>
    </div>
  )
}
