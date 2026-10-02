import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type BookingStatus =
  | "pending"
  | "confirmed"
  | "in_progress"
  | "awaiting_approval"
  | "ready"
  | "completed"
  | "cancelled";

export type DeliveryMode = "walk_in" | "pickup";

export type RepairPaymentMode = "online" | "at_garage";

export type RepairPaymentStatus = "pending" | "paid" | "refunded";

export interface Booking {
  id: number;
  customer_id: number;
  provider_id: number;
  vehicle_id: number;
  service_id: number | null;
  status: BookingStatus;
  delivery_mode: DeliveryMode;
  pickup_address: string | null;
  scheduled_at: string;
  booking_fee: string;
  booking_fee_gst_amount: string;
  repair_cost: string;
  repair_payment_mode: RepairPaymentMode | null;
  repair_payment_status: RepairPaymentStatus | null;
  booking_fee_refunded: boolean;
  idempotency_key: string;
  version: number;
  created_at: string;
  updated_at: string | null;
  // Expanded relations (when included by backend)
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
  service?: {
    id: number;
    name: string;
    price: string;
  };
}

export interface BookingSlot {
  time: string;
  available: boolean;
  reason?: string;
}

export interface CreateBookingDTO {
  provider_id: number;
  vehicle_id: number;
  service_id: number;
  delivery_mode: DeliveryMode;
  pickup_address?: string;
  scheduled_at: string;
  pickup_tnc_accepted?: boolean;
  idempotency_key: string;
}

export interface BookingListParams {
  status?: BookingStatus;
  page?: number;
  limit?: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface BackendPaginated<T> {
  data: T[];
  meta: { page: number; page_size: number; total: number; total_pages: number };
}

export function mapPaginated<T>(raw: BackendPaginated<T>): PaginatedResponse<T> {
  return {
    items: raw.data,
    total: raw.meta.total,
    page: raw.meta.page,
    limit: raw.meta.page_size,
    pages: raw.meta.total_pages,
  };
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * List bookings for the authenticated user with optional filters.
 * GET /customers/me/bookings (backend names the page size `page_size`)
 */
export async function getBookings(
  params?: BookingListParams,
): Promise<PaginatedResponse<Booking>> {
  const { limit, ...rest } = params ?? {};
  const { data } = await api.get<BackendPaginated<Booking>>(
    "/customers/me/bookings",
    { params: limit === undefined ? rest : { ...rest, page_size: limit } },
  );
  return mapPaginated(data);
}

/**
 * Get a single booking by ID.
 * GET /bookings/{id}
 */
export async function getBooking(id: number): Promise<Booking> {
  const { data } = await api.get<Booking>(`/bookings/${id}`);
  return data;
}

/**
 * Create a new booking (initiates Razorpay order for booking fee payment).
 * POST /bookings
 */
export async function createBooking(
  payload: CreateBookingDTO,
): Promise<Booking> {
  const { data } = await api.post<Booking>("/bookings", payload);
  return data;
}

/**
 * Cancel a booking with a reason.
 * PUT /bookings/{id}/cancel
 */
export async function cancelBooking(
  id: number,
  reason: string,
): Promise<Booking> {
  const { data } = await api.put<Booking>(`/bookings/${id}/cancel`, {
    reason,
  });
  return data;
}

/**
 * Get available time slots for a provider on a given date.
 * GET /providers/{providerId}/slots?date=YYYY-MM-DD
 */
export async function getBookingSlots(
  providerId: number,
  date: string,
): Promise<BookingSlot[]> {
  const { data } = await api.get<BookingSlot[]>(
    `/providers/${providerId}/slots`,
    {
      params: { date },
    },
  );
  return data;
}
