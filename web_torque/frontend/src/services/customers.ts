import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface CustomerProfile {
  id: number;
  phone: string;
  full_name: string;
  email: string | null;
  kyc_status: "pending" | "verified" | "rejected";
  status: "active" | "suspended" | "inactive";
  created_at: string;
  updated_at: string | null;
}

export interface UpdateProfileDTO {
  full_name?: string;
  email?: string;
}

export type FuelType = "petrol" | "diesel" | "cng" | "electric" | "hybrid";

export type VehicleType = "car" | "two_wheeler";

export type TerrainProfile = "city" | "highway" | "mixed" | "rough";

export type MonthlyKmBand = "lt_500" | "500_1500" | "1500_3000" | "gt_3000";

export interface Vehicle {
  id: number;
  customer_id: number;
  registration_number: string;
  make: string;
  model: string;
  year: number;
  fuel_type: FuelType;
  vehicle_type: VehicleType;
  terrain_profile: TerrainProfile | null;
  monthly_km_band: MonthlyKmBand | null;
  rc_expiry_date: string | null;
  verification_source: "digilocker" | "manual";
  verification_status: "pending" | "verified" | "failed";
  created_at: string;
  updated_at: string | null;
}

export interface AddVehicleDTO {
  registration_number: string;
  terrain_profile: TerrainProfile;
  monthly_km_band: MonthlyKmBand;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Get the authenticated customer's profile.
 * GET /customers/me
 */
export async function getProfile(): Promise<CustomerProfile> {
  const { data } = await api.get<CustomerProfile>("/customers/me");
  return data;
}

/**
 * Update the authenticated customer's profile.
 * PUT /customers/me
 */
export async function updateProfile(
  payload: UpdateProfileDTO,
): Promise<CustomerProfile> {
  const { data } = await api.put<CustomerProfile>("/customers/me", payload);
  return data;
}

/**
 * Get the authenticated customer's vehicles.
 * GET /customers/me/vehicles
 */
export async function getVehicles(): Promise<Vehicle[]> {
  const { data } = await api.get<Vehicle[]>("/customers/me/vehicles");
  return data;
}

/**
 * Add a vehicle via RC verification (DigiLocker).
 * POST /customers/me/vehicles
 */
export async function addVehicle(payload: AddVehicleDTO): Promise<Vehicle> {
  const { data } = await api.post<Vehicle>("/customers/me/vehicles", payload);
  return data;
}

/**
 * Delete a vehicle from the customer's account.
 * DELETE /customers/me/vehicles/{id}
 */
export async function deleteVehicle(id: number): Promise<void> {
  await api.delete(`/customers/me/vehicles/${id}`);
}

// ---------------------------------------------------------------------------
// Maintenance panel (MOD-026)
// ---------------------------------------------------------------------------

export type MaintenanceStatus = "due" | "due_soon" | "not_due" | "not_needed";

export interface MaintenanceInsight {
  task_code: string;
  task_label: string;
  status: MaintenanceStatus;
  recommendation: string;
  reason: string;
  interval_km: number | null;
  interval_months: number | null;
  generated_at: string;
}

export interface VehicleMaintenance {
  vehicle_id: number;
  make: string;
  model: string;
  year: number;
  registration_number: string;
  insights: MaintenanceInsight[];
}

/**
 * Get every vehicle's precomputed maintenance insights.
 * GET /customers/me/maintenance
 */
export async function getMaintenancePanel(): Promise<VehicleMaintenance[]> {
  const { data } = await api.get<VehicleMaintenance[]>(
    "/customers/me/maintenance",
  );
  return data;
}
