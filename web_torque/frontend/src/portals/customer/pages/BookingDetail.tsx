import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { ArrowLeft, MapPin, Clock, Wrench, Car as CarIcon } from 'lucide-react'
import {
  Button,
  Card,
  StatusBadge,
  StatusStepper,
  Skeleton,
  Modal,
  StarRating,
  Textarea,
  Input,
} from '@/design-system'
import { getBooking, cancelBooking } from '@/services/bookings'
import { submitReview, type SubmitReviewDTO } from '@/services/reviews'
import { format } from 'date-fns'

function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  return num.toLocaleString('en-IN')
}

function computeGST(baseCost: number) {
  const cgst = baseCost * 0.09
  const sgst = baseCost * 0.09
  return { cgst, sgst, totalGST: cgst + sgst }
}

export default function BookingDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [showCancelModal, setShowCancelModal] = useState(false)
  const [cancelReason, setCancelReason] = useState('')
  const [showReviewForm, setShowReviewForm] = useState(false)
  const [rating, setRating] = useState(0)

  const bookingId = parseInt(id!, 10)

  const { data: booking, isLoading } = useQuery({
    queryKey: ['booking', bookingId],
    queryFn: () => getBooking(bookingId),
    enabled: !isNaN(bookingId),
  })

  const cancelMutation = useMutation({
    mutationFn: () => cancelBooking(bookingId, cancelReason),
    onSuccess: () => {
      setShowCancelModal(false)
      setCancelReason('')
      queryClient.invalidateQueries({ queryKey: ['booking', bookingId] })
      queryClient.invalidateQueries({ queryKey: ['bookings'] })
    },
  })

  const reviewForm = useForm<{ comment: string }>()
  const reviewMutation = useMutation({
    mutationFn: (data: SubmitReviewDTO) => submitReview(bookingId, data),
    onSuccess: () => {
      setShowReviewForm(false)
      queryClient.invalidateQueries({ queryKey: ['booking', bookingId] })
      queryClient.invalidateQueries({ queryKey: ['reviews'] })
    },
  })

  const canCancel =
    booking?.status === 'pending' || booking?.status === 'confirmed'
  const canReview = booking?.status === 'completed'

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

  if (!booking) {
    return (
      <div className="text-center py-12">
        <p className="text-content-secondary">Booking not found.</p>
        <Button variant="ghost" onClick={() => navigate('/customer/bookings')} className="mt-4">
          Go to Bookings
        </Button>
      </div>
    )
  }

  const repairCost = parseFloat(booking.repair_cost)
  const bookingFee = parseFloat(booking.booking_fee)
  const bookingFeeGST = parseFloat(booking.booking_fee_gst_amount)
  const { cgst, sgst } = computeGST(repairCost)
  const platformFee = bookingFee + bookingFeeGST
  const totalEstimate = repairCost + cgst + sgst + platformFee

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => navigate('/customer/bookings')}
          className="p-2 rounded-md hover:bg-surface-subtle transition-colors duration-150"
          aria-label="Go back"
        >
          <ArrowLeft className="h-5 w-5 text-content-secondary" />
        </button>
        <div>
          <h1 className="text-xl font-bold text-content-heading">
            Booking #{booking.id}
          </h1>
          <div className="flex items-center gap-2 mt-0.5">
            <StatusBadge status={booking.status} />
          </div>
        </div>
      </div>

      {/* Status Stepper */}
      <Card className="p-4 md:p-6">
        <StatusStepper currentStatus={booking.status} />
      </Card>

      {/* Booking Info */}
      <Card className="p-4 md:p-6 space-y-4">
        <h2 className="text-lg font-semibold text-content-heading">Booking Details</h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="flex items-start gap-3">
            <Wrench className="h-5 w-5 text-content-muted mt-0.5 shrink-0" />
            <div>
              <p className="text-sm text-content-muted">Service</p>
              <p className="text-sm font-medium text-content-body">
                {booking.service?.name || 'Service'}
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <MapPin className="h-5 w-5 text-content-muted mt-0.5 shrink-0" />
            <div>
              <p className="text-sm text-content-muted">Provider</p>
              <p className="text-sm font-medium text-content-body">
                {booking.provider?.business_name || `Provider #${booking.provider_id}`}
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <CarIcon className="h-5 w-5 text-content-muted mt-0.5 shrink-0" />
            <div>
              <p className="text-sm text-content-muted">Vehicle</p>
              <p className="text-sm font-medium text-content-body">
                {booking.vehicle
                  ? `${booking.vehicle.make} ${booking.vehicle.model} (${booking.vehicle.registration_number})`
                  : `Vehicle #${booking.vehicle_id}`}
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <Clock className="h-5 w-5 text-content-muted mt-0.5 shrink-0" />
            <div>
              <p className="text-sm text-content-muted">Scheduled</p>
              <p className="text-sm font-medium text-content-body">
                {format(new Date(booking.scheduled_at), 'dd MMM yyyy, hh:mm a')}
              </p>
            </div>
          </div>
        </div>

        <div>
          <p className="text-sm text-content-muted">Delivery Mode</p>
          <p className="text-sm font-medium text-content-body capitalize">
            {booking.delivery_mode === 'walk_in' ? 'Walk-in / Drop-off' : 'Pickup'}
          </p>
        </div>
      </Card>

      {/* Price Breakdown */}
      <Card className="p-4 md:p-6 space-y-3">
        <h2 className="text-lg font-semibold text-content-heading">Price Breakdown</h2>

        <div className="flex justify-between text-sm text-content-body">
          <span>Base Repair Cost</span>
          <span>&#8377;{formatINR(repairCost)}</span>
        </div>
        <div className="flex justify-between text-sm text-content-secondary">
          <span>CGST (9%)</span>
          <span>&#8377;{formatINR(cgst.toFixed(2))}</span>
        </div>
        <div className="flex justify-between text-sm text-content-secondary">
          <span>SGST (9%)</span>
          <span>&#8377;{formatINR(sgst.toFixed(2))}</span>
        </div>
        <div className="border-t border-border pt-2 flex justify-between text-sm text-content-body">
          <span>Platform Fee (Booking Fee + GST)</span>
          <span>&#8377;{formatINR(platformFee.toFixed(2))}</span>
        </div>
        <div className="border-t border-border pt-2 flex justify-between text-sm font-semibold text-content-heading">
          <span>Estimated Total</span>
          <span>&#8377;{formatINR(totalEstimate.toFixed(2))}</span>
        </div>
      </Card>

      {/* Action Buttons */}
      <div className="flex flex-wrap gap-3">
        {canCancel && (
          <Button
            variant="danger"
            onClick={() => setShowCancelModal(true)}
          >
            Cancel Booking
          </Button>
        )}
        {canReview && !showReviewForm && (
          <Button
            variant="primary"
            onClick={() => setShowReviewForm(true)}
          >
            Submit Review
          </Button>
        )}
      </div>

      {/* Review Form */}
      {showReviewForm && (
        <Card className="p-4 md:p-6 space-y-4">
          <h2 className="text-lg font-semibold text-content-heading">
            Rate Your Experience
          </h2>
          <form
            onSubmit={reviewForm.handleSubmit((data) =>
              reviewMutation.mutate({ rating, comment: data.comment }),
            )}
            className="space-y-4"
          >
            <div>
              <p className="text-sm font-medium text-content-body mb-2">Rating</p>
              <StarRating value={rating} onChange={setRating} size="lg" />
              {rating === 0 && reviewMutation.error && (
                <p className="text-sm text-error mt-1">Please select a rating</p>
              )}
            </div>
            <Textarea
              label="Comment"
              placeholder="Tell us about your experience..."
              {...reviewForm.register('comment', {
                required: 'Comment is required',
                minLength: { value: 10, message: 'Comment must be at least 10 characters' },
              })}
              error={reviewForm.formState.errors.comment?.message}
            />
            {reviewMutation.error && (
              <p className="text-sm text-error">
                {(reviewMutation.error as { message?: string }).message || 'Failed to submit review'}
              </p>
            )}
            <div className="flex gap-3">
              <Button type="submit" loading={reviewMutation.isPending} disabled={rating === 0}>
                Submit Review
              </Button>
              <Button variant="ghost" onClick={() => setShowReviewForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Cancel Confirmation Modal */}
      <Modal
        open={showCancelModal}
        onClose={() => {
          setShowCancelModal(false)
          setCancelReason('')
        }}
        title="Cancel this booking?"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setShowCancelModal(false)
                setCancelReason('')
              }}
              disabled={cancelMutation.isPending}
            >
              Keep Booking
            </Button>
            <Button
              variant="danger"
              onClick={() => cancelMutation.mutate()}
              loading={cancelMutation.isPending}
            >
              Yes, cancel
            </Button>
          </>
        }
      >
        <p className="text-sm text-content-secondary mb-3">
          This action cannot be undone. Your booking fee may be forfeited if you cancel within 2 hours of the scheduled time.
        </p>
        <Input
          label="Cancellation Reason"
          placeholder="Why are you cancelling?"
          value={cancelReason}
          onChange={(e) => setCancelReason(e.target.value)}
        />
      </Modal>
    </div>
  )
}
