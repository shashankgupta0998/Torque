import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type QuoteRequestStatus =
  | "open"
  | "responded"
  | "accepted"
  | "rejected"
  | "expired";

export interface QuoteRequest {
  id: number;
  customer_id: number;
  provider_id: number;
  vehicle_id: number;
  description: string;
  photos: string[];
  status: QuoteRequestStatus;
  quoted_price: string | null;
  quoted_duration_minutes: number | null;
  provider_note: string | null;
  responded_at: string | null;
  expires_at: string;
  created_at: string;
  updated_at: string | null;
  provider?: {
    id: number;
    business_name: string;
    city: string;
  };
  vehicle?: {
    id: number;
    registration_number: string;
    make: string;
    model: string;
  };
}

export interface CreateQuoteRequestDTO {
  provider_id: number;
  vehicle_id: number;
  description: string;
  photos?: string[];
}

export type QuoteRespondAction = "accept" | "reject";

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Create a custom quote request for a provider.
 * POST /quote-requests
 */
export async function createQuoteRequest(
  payload: CreateQuoteRequestDTO,
): Promise<QuoteRequest> {
  const { data } = await api.post<QuoteRequest>("/quote-requests", payload);
  return data;
}

/**
 * Get all quote requests for the authenticated user.
 * GET /quote-requests
 */
export async function getQuoteRequests(): Promise<QuoteRequest[]> {
  const { data } = await api.get<QuoteRequest[]>("/quote-requests");
  return data;
}

/**
 * Get a single quote request by ID.
 * GET /quote-requests/{id}
 */
export async function getQuoteRequest(id: number): Promise<QuoteRequest> {
  const { data } = await api.get<QuoteRequest>(`/quote-requests/${id}`);
  return data;
}

/**
 * Accept or reject a provider's quote response.
 * PUT /quote-requests/{id}/respond
 */
export async function respondToQuote(
  id: number,
  action: QuoteRespondAction,
): Promise<QuoteRequest> {
  const { data } = await api.put<QuoteRequest>(
    `/quote-requests/${id}/respond`,
    { action },
  );
  return data;
}
