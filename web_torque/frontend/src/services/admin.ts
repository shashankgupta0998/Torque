import api from "@/services/api";
import { type PaginatedResponse, type BackendPaginated, mapPaginated, type Booking } from "@/services/bookings";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface DashboardAnalytics {
  total_bookings: number;
  active_bookings: number;
  completed_bookings: number;
  cancelled_bookings: number;
  total_revenue: string;
  total_providers: number;
  total_customers: number;
  total_drivers: number;
  bookings_by_status: Record<string, number>;
  revenue_by_month: Array<{
    month: string;
    revenue: string;
  }>;
}

export interface AdminProvider {
  id: number;
  business_name: string;
  city: string;
  owner_id: number;
  owner_name: string;
  status: "active" | "suspended" | "inactive";
  rating_score: string | null;
  review_count: number;
  bay_count: number;
  created_at: string;
}

export interface AdminInvoice {
  id: number;
  booking_id: number;
  provider_id: number;
  customer_id: number;
  invoice_number: string;
  booking_fee: string;
  booking_fee_gst_amount: string;
  repair_cost: string;
  total_amount: string;
  status: "pending" | "paid" | "cancelled";
  created_at: string;
}

export interface PlatformConfigEntry {
  key: string;
  value: string;
  updated_at: string | null;
}

export interface AdminLog {
  id: number;
  admin_id: number;
  action: string;
  entity_type: string;
  entity_id: number;
  note: string | null;
  result: "pending" | "success" | "failed";
  created_at: string;
  admin?: {
    id: number;
    full_name: string;
  };
}

export interface Dispute {
  id: number;
  booking_id: number;
  raised_by_id: number;
  raised_by_role: string;
  reason: string;
  status: "open" | "under_review" | "resolved" | "dismissed";
  resolution_note: string | null;
  resolved_by_id: number | null;
  resolved_at: string | null;
  created_at: string;
  booking?: {
    id: number;
    status: string;
    customer_id: number;
    provider_id: number;
  };
}

export interface ResolveDisputeDTO {
  status: "resolved" | "dismissed";
  resolution_note: string;
}

export interface KYCReview {
  id: number;
  user_id: number;
  user_name: string;
  user_type: "customer" | "driver";
  document_type: "aadhaar" | "driving_license" | "police_verification" | "rc";
  status: "pending" | "approved" | "rejected";
  submitted_at: string;
  reviewed_at: string | null;
  rejection_reason: string | null;
}

export interface ReconciliationAlert {
  id: number;
  alert_type: string;
  description: string;
  amount: string | null;
  status: "open" | "resolved";
  resolution_note: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface DisputeMessage {
  id: number;
  dispute_id: number;
  sender_id: number;
  sender_role: string;
  message: string;
  created_at: string;
}

export interface CreateProviderDTO {
  business_name: string;
  email: string;
  address: string;
  city: string;
  phone?: string;
}

export interface AdminListParams {
  page?: number;
  limit?: number;
  status?: string;
  search?: string;
  city?: string;
  verification_status?: string;
  date_from?: string;
  date_to?: string;
  provider_id?: number;
  entity_type?: string;
  type?: string;
}

export interface AdminLogParams {
  page?: number;
  limit?: number;
  action?: string;
  admin_id?: number;
  entity_type?: string;
  date_from?: string;
  date_to?: string;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Get dashboard analytics summary.
 * GET /admin/analytics
 */
export async function getDashboardAnalytics(): Promise<DashboardAnalytics> {
  const { data } = await api.get<DashboardAnalytics>("/admin/analytics");
  return data;
}

/**
 * Get all providers (admin view with extra fields).
 * GET /admin/providers
 */
export async function getProviders(
  params?: AdminListParams,
): Promise<PaginatedResponse<AdminProvider>> {
  const { data } = await api.get<BackendPaginated<AdminProvider>>(
    "/admin/providers",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Get all bookings (admin view).
 * GET /admin/bookings
 */
export async function getBookings(
  params?: AdminListParams,
): Promise<PaginatedResponse<Booking>> {
  const { data } = await api.get<BackendPaginated<Booking>>(
    "/admin/bookings",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Get all invoices (admin view).
 * GET /admin/invoices
 */
export async function getInvoices(
  params?: AdminListParams,
): Promise<PaginatedResponse<AdminInvoice>> {
  const { data } = await api.get<BackendPaginated<AdminInvoice>>(
    "/admin/invoices",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Get all platform configuration entries.
 * GET /admin/config
 */
export async function getConfig(): Promise<PlatformConfigEntry[]> {
  const { data } = await api.get<PlatformConfigEntry[]>("/admin/config");
  return data;
}

/**
 * Update a single platform configuration value.
 * PUT /admin/config
 */
export async function updateConfig(
  key: string,
  value: string,
): Promise<PlatformConfigEntry> {
  const { data } = await api.put<PlatformConfigEntry>("/admin/config", {
    key,
    value,
  });
  return data;
}

/**
 * Get admin audit logs.
 * GET /admin/logs
 */
export async function getLogs(
  params?: AdminLogParams,
): Promise<PaginatedResponse<AdminLog>> {
  const { data } = await api.get<BackendPaginated<AdminLog>>("/admin/logs", {
    params,
  });
  return mapPaginated(data);
}

/**
 * Get disputes.
 * GET /admin/disputes
 */
export async function getDisputes(
  params?: AdminListParams,
): Promise<PaginatedResponse<Dispute>> {
  const { data } = await api.get<BackendPaginated<Dispute>>(
    "/admin/disputes",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Resolve or dismiss a dispute.
 * PUT /admin/disputes/{id}/resolve
 */
export async function resolveDispute(
  id: number,
  payload: ResolveDisputeDTO,
): Promise<Dispute> {
  const { data } = await api.put<Dispute>(
    `/admin/disputes/${id}/resolve`,
    payload,
  );
  return data;
}

/**
 * Create a new provider.
 * POST /admin/providers
 */
export async function createProvider(
  payload: CreateProviderDTO,
): Promise<AdminProvider> {
  const { data } = await api.post<AdminProvider>("/admin/providers", payload);
  return data;
}

/**
 * Update provider status (suspend/activate).
 * PUT /admin/providers/{id}/status
 */
export async function updateProviderStatus(
  id: number,
  status: "active" | "suspended",
): Promise<AdminProvider> {
  const { data } = await api.put<AdminProvider>(
    `/admin/providers/${id}/status`,
    { status },
  );
  return data;
}

/**
 * Override booking status (admin).
 * PUT /admin/bookings/{id}/status
 */
export async function overrideBookingStatus(
  id: number,
  status: string,
  reason: string,
): Promise<Booking> {
  const { data } = await api.put<Booking>(`/admin/bookings/${id}/status`, {
    status,
    reason,
  });
  return data;
}

/**
 * Settle (mark as paid) an invoice.
 * PUT /admin/invoices/{id}/settle
 */
export async function settleInvoice(id: number): Promise<AdminInvoice> {
  const { data } = await api.put<AdminInvoice>(
    `/admin/invoices/${id}/settle`,
  );
  return data;
}

/**
 * Get KYC review queue.
 * GET /admin/kyc-reviews
 */
export async function getKYCReviews(
  params?: AdminListParams,
): Promise<PaginatedResponse<KYCReview>> {
  const { data } = await api.get<BackendPaginated<KYCReview>>(
    "/admin/kyc-reviews",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Approve or reject a KYC submission.
 * PUT /admin/kyc-reviews/{id}
 */
export async function reviewKYC(
  id: number,
  action: "approved" | "rejected",
  reason?: string,
): Promise<KYCReview> {
  const { data } = await api.put<KYCReview>(`/admin/kyc-reviews/${id}`, {
    status: action,
    rejection_reason: reason,
  });
  return data;
}

/**
 * Get dispute messages.
 * GET /admin/disputes/{id}/messages
 */
export async function getDisputeMessages(
  id: number,
): Promise<DisputeMessage[]> {
  const { data } = await api.get<DisputeMessage[]>(
    `/admin/disputes/${id}/messages`,
  );
  return data;
}

/**
 * Add a message to a dispute thread.
 * POST /admin/disputes/{id}/messages
 */
export async function addDisputeMessage(
  id: number,
  message: string,
): Promise<DisputeMessage> {
  const { data } = await api.post<DisputeMessage>(
    `/admin/disputes/${id}/messages`,
    { message },
  );
  return data;
}

/**
 * Get reconciliation alerts.
 * GET /admin/reconciliation-alerts
 */
export async function getReconciliationAlerts(
  params?: AdminListParams,
): Promise<PaginatedResponse<ReconciliationAlert>> {
  const { data } = await api.get<BackendPaginated<ReconciliationAlert>>(
    "/admin/reconciliation-alerts",
    { params },
  );
  return mapPaginated(data);
}

/**
 * Resolve a reconciliation alert.
 * PUT /admin/reconciliation-alerts/{id}/resolve
 */
export async function resolveReconciliationAlert(
  id: number,
  resolution_note: string,
): Promise<ReconciliationAlert> {
  const { data } = await api.put<ReconciliationAlert>(
    `/admin/reconciliation-alerts/${id}/resolve`,
    { resolution_note },
  );
  return data;
}
