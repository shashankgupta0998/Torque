import api from "@/services/api";
import { type PaginatedResponse, type BackendPaginated, mapPaginated, type Booking, type BookingStatus } from "@/services/bookings";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ProviderBookingListParams {
  status?: BookingStatus;
  page?: number;
  limit?: number;
}

export interface Driver {
  id: number;
  user_id: number;
  full_name: string;
  phone: string;
  kyc_overall_status: string;
  status: "active" | "suspended" | "inactive";
  assigned_tasks_count: number;
  created_at: string;
  updated_at: string | null;
}

export interface AddDriverDTO {
  phone: string;
  full_name: string;
  password: string;
}

export interface ProviderInvoice {
  id: number;
  booking_id: number | null;
  invoice_number: string;
  type: "per_booking" | "monthly";
  booking_fee: string;
  booking_fee_gst_amount: string;
  repair_cost: string;
  total_amount: string;
  status: "pending" | "paid" | "cancelled";
  month: number | null;
  year: number | null;
  due_date: string | null;
  created_at: string;
}

export interface ProviderServiceItem {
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
  };
}

export interface UpdateServiceDTO {
  name?: string;
  description?: string;
  price?: string;
  estimated_duration_minutes?: number;
  is_active?: boolean;
  vehicle_type?: "car" | "two_wheeler" | "both";
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Get bookings assigned to the authenticated provider.
 * GET /provider/bookings
 */
export async function getMyBookings(
  params?: ProviderBookingListParams,
): Promise<PaginatedResponse<Booking>> {
  const { data } = await api.get<BackendPaginated<Booking>>(
    "/provider/bookings",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Update a booking's status (e.g., confirm, start work, mark ready).
 * PUT /provider/bookings/{id}/status
 */
export async function updateBookingStatus(
  id: number,
  status: string,
): Promise<Booking> {
  const { data } = await api.put<Booking>(
    `/provider/bookings/${id}/status`,
    { status },
  );
  return data;
}

/**
 * Get all drivers under the authenticated provider.
 * GET /provider/drivers
 */
export async function getMyDrivers(): Promise<Driver[]> {
  const { data } = await api.get<Driver[]>("/provider/drivers");
  return data;
}

/**
 * Add a new driver to the authenticated provider.
 * POST /provider/drivers
 */
export async function addDriver(payload: AddDriverDTO): Promise<Driver> {
  const { data } = await api.post<Driver>(
    "/provider/drivers",
    payload,
  );
  return data;
}

/**
 * Get all invoices for the authenticated provider.
 * GET /provider/invoices
 */
export async function getMyInvoices(): Promise<ProviderInvoice[]> {
  const { data } = await api.get<ProviderInvoice[]>(
    "/provider/invoices",
  );
  return data;
}

/**
 * Get the authenticated provider's service menu.
 * GET /provider/services
 */
export async function getMyServices(): Promise<ProviderServiceItem[]> {
  const { data } = await api.get<ProviderServiceItem[]>(
    "/provider/services",
  );
  return data;
}

/**
 * Update a service in the provider's menu.
 * PUT /provider/services/{id}
 */
export async function updateService(
  id: number,
  payload: UpdateServiceDTO,
): Promise<ProviderServiceItem> {
  const { data } = await api.put<ProviderServiceItem>(
    `/provider/services/${id}`,
    payload,
  );
  return data;
}

/**
 * Create a new service in the provider's menu.
 * POST /provider/services
 */
export async function createService(
  payload: Omit<UpdateServiceDTO, 'is_active'> & { category_id: number; name: string; price: string },
): Promise<ProviderServiceItem> {
  const { data } = await api.post<ProviderServiceItem>(
    "/provider/services",
    payload,
  );
  return data;
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

export interface DashboardStats {
  todays_bookings: number;
  pending_acceptance: number;
  active_jobs: number;
  monthly_revenue: number;
}

export interface ActivityFeedItem {
  id: number;
  type: string;
  message: string;
  timestamp: string;
  booking_id?: number;
}

/**
 * Get dashboard statistics for the provider.
 * GET /provider/dashboard/stats
 */
export async function getDashboardStats(): Promise<DashboardStats> {
  const { data } = await api.get<DashboardStats>(
    "/provider/dashboard/stats",
  );
  return data;
}

/**
 * Get recent activity feed for the provider.
 * GET /provider/dashboard/activity
 */
export async function getActivityFeed(): Promise<ActivityFeedItem[]> {
  const { data } = await api.get<ActivityFeedItem[]>(
    "/provider/dashboard/activity",
  );
  return data;
}

// ---------------------------------------------------------------------------
// Quote Requests
// ---------------------------------------------------------------------------

export interface QuoteRequest {
  id: number;
  customer_id: number;
  customer_name: string;
  description: string;
  photos: string[];
  status: "pending" | "responded" | "accepted" | "rejected" | "expired";
  quoted_price: string | null;
  estimated_time: string | null;
  provider_notes: string | null;
  created_at: string;
  updated_at: string | null;
  vehicle?: {
    id: number;
    registration_number: string;
    make: string;
    model: string;
  };
}

export interface RespondToQuoteDTO {
  quoted_price: string;
  estimated_time: string;
  notes?: string;
}

/**
 * Get quote requests for this provider.
 * GET /provider/quote-requests
 */
export async function getMyQuoteRequests(): Promise<QuoteRequest[]> {
  const { data } = await api.get<QuoteRequest[]>(
    "/provider/quote-requests",
  );
  return data;
}

/**
 * Respond to a quote request with pricing.
 * PUT /provider/quote-requests/{id}/respond
 */
export async function respondToQuote(
  id: number,
  payload: RespondToQuoteDTO,
): Promise<QuoteRequest> {
  const { data } = await api.put<QuoteRequest>(
    `/provider/quote-requests/${id}/respond`,
    payload,
  );
  return data;
}

// ---------------------------------------------------------------------------
// Provider Profile
// ---------------------------------------------------------------------------

export interface ProviderProfile {
  id: number;
  business_name: string;
  city: string;
  address: string;
  latitude: number | null;
  longitude: number | null;
  phone: string;
  email: string | null;
  description: string | null;
  photos: string[];
  rating_score: string | null;
  review_count: number;
  kyc_status: string;
  bay_count: number;
  working_hours: Record<string, { open: string; close: string }> | null;
  blocked_dates: string[];
  pickup_enabled: boolean;
  pickup_radius_km: number | null;
  gst_number: string | null;
  insurance_declaration_at: string | null;
  created_at: string;
  updated_at: string | null;
}

export interface UpdateProviderProfileDTO {
  business_name?: string;
  address?: string;
  city?: string;
  description?: string;
  phone?: string;
  email?: string;
  bay_count?: number;
  working_hours?: Record<string, { open: string; close: string }>;
  blocked_dates?: string[];
  pickup_enabled?: boolean;
  pickup_radius_km?: number;
}

/**
 * Get the authenticated provider's profile.
 * GET /provider/profile
 */
export async function getMyProfile(): Promise<ProviderProfile> {
  const { data } = await api.get<ProviderProfile>(
    "/provider/profile",
  );
  return data;
}

/**
 * Update the authenticated provider's profile.
 * PUT /provider/profile
 */
export async function updateMyProfile(
  payload: UpdateProviderProfileDTO,
): Promise<ProviderProfile> {
  const { data } = await api.put<ProviderProfile>(
    "/provider/profile",
    payload,
  );
  return data;
}

/**
 * Upload profile photo. Returns the URL.
 * POST /provider/profile/photo
 */
export async function uploadProfilePhoto(file: File): Promise<{ url: string }> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<{ url: string }>(
    "/provider/profile/photo",
    form,
    { headers: { "Content-Type": "multipart/form-data" } },
  );
  return data;
}

// ---------------------------------------------------------------------------
// Driver management extras
// ---------------------------------------------------------------------------

/**
 * Toggle driver active status.
 * PUT /provider/drivers/{id}/toggle-status
 */
export async function toggleDriverStatus(
  id: number,
): Promise<Driver> {
  const { data } = await api.put<Driver>(
    `/provider/drivers/${id}/toggle-status`,
  );
  return data;
}

// ---------------------------------------------------------------------------
// Monthly Invoices
// ---------------------------------------------------------------------------

export interface MonthlyInvoice {
  id: number;
  invoice_number: string;
  month: number;
  year: number;
  total_bookings: number;
  total_revenue: string;
  platform_fee: string;
  cgst_amount: string;
  sgst_amount: string;
  total_amount_with_gst: string;
  net_payable: string;
  status: "pending" | "paid" | "overdue";
  due_date: string;
  created_at: string;
}

/**
 * Get monthly invoices for the provider.
 * GET /provider/monthly-invoices
 */
export async function getMonthlyInvoices(): Promise<MonthlyInvoice[]> {
  const { data } = await api.get<MonthlyInvoice[]>(
    "/provider/monthly-invoices",
  );
  return data;
}
