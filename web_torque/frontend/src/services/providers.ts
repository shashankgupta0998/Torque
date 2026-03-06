import api from "@/services/api";
import { type PaginatedResponse, type BackendPaginated, mapPaginated } from "@/services/bookings";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface WorkingHours {
  open: string;
  close: string;
}

export interface ProviderSummary {
  id: number;
  business_name: string;
  city: string;
  address: string;
  lat: number | null;
  lng: number | null;
  rating_score: string | null;
  review_count: number;
  ranking_score: number;
  bay_count: number;
  pickup_enabled: boolean;
  pickup_radius_km: number | null;
  photos: string[];
  working_hours: Record<string, WorkingHours> | null;
  distance_km?: number;
}

export interface ProviderDetail extends ProviderSummary {
  description: string | null;
  gst_number: string | null;
  blocked_dates: string[];
  insurance_declaration_at: string | null;
  acceptance_rate_30d: string | null;
  bookings_30d: number;
  service_count: number;
  created_at: string;
  updated_at: string | null;
}

export interface ProviderService {
  id: number;
  provider_id: number;
  category_id: number;
  name: string;
  description: string | null;
  price: string;
  estimated_duration_minutes: number;
  is_active: boolean;
  vehicle_type: "car" | "two_wheeler" | "both";
  created_at: string;
  updated_at: string | null;
  category?: {
    id: number;
    name: string;
    slug: string;
  };
}

export interface ProviderReview {
  id: number;
  booking_id: number;
  reviewer_id: number;
  rating: number;
  comment: string;
  is_spam_flagged: boolean;
  created_at: string;
  reviewer?: {
    id: number;
    full_name: string;
  };
}

export interface SearchProvidersParams {
  city: string;
  service_type?: string;
  lat?: number;
  lng?: number;
  page?: number;
  limit?: number;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Search for service providers with filters.
 * GET /providers
 */
export async function searchProviders(
  params: SearchProvidersParams,
): Promise<PaginatedResponse<ProviderSummary>> {
  const { data } = await api.get<BackendPaginated<ProviderSummary>>(
    "/providers",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Get a single provider's full profile.
 * GET /providers/{id}
 */
export async function getProvider(id: number): Promise<ProviderDetail> {
  const { data } = await api.get<ProviderDetail>(`/providers/${id}`);
  return data;
}

/**
 * Get a provider's available services.
 * GET /providers/{id}/services
 */
export async function getProviderServices(
  id: number,
): Promise<ProviderService[]> {
  const { data } = await api.get<ProviderService[]>(
    `/providers/${id}/services`,
  );
  return data;
}

/**
 * Get reviews for a provider.
 * GET /providers/{id}/reviews
 */
export async function getProviderReviews(
  id: number,
): Promise<ProviderReview[]> {
  const { data } = await api.get<ProviderReview[]>(
    `/providers/${id}/reviews`,
  );
  return data;
}
