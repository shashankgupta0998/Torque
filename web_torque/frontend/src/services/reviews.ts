import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface Review {
  id: number;
  booking_id: number;
  reviewer_id: number;
  reviewee_id: number;
  reviewee_type: "provider" | "driver";
  rating: number;
  comment: string;
  is_spam_flagged: boolean;
  created_at: string;
  booking?: {
    id: number;
    provider_id: number;
    service_id: number | null;
  };
  reviewee?: {
    id: number;
    business_name?: string;
    full_name?: string;
  };
}

export interface SubmitReviewDTO {
  rating: number;
  comment: string;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Submit a review for a completed booking.
 * POST /reviews
 */
export async function submitReview(
  bookingId: number,
  payload: SubmitReviewDTO,
): Promise<Review> {
  const { data } = await api.post<Review>("/reviews", {
    booking_id: bookingId,
    ...payload,
  });
  return data;
}

/**
 * Get all reviews submitted by the authenticated user.
 * GET /reviews/me
 */
export async function getMyReviews(): Promise<Review[]> {
  const { data } = await api.get<Review[]>("/reviews/me");
  return data;
}
