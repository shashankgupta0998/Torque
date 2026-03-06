import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type DriverTaskStatus =
  | "assigned"
  | "en_route_to_customer"
  | "vehicle_picked_up"
  | "delivered_to_garage"
  | "en_route_return"
  | "returned_to_customer";

export interface DriverTask {
  id: number;
  booking_id: number;
  driver_id: number;
  status: DriverTaskStatus;
  pickup_address: string | null;
  drop_address: string | null;
  assigned_at: string;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string | null;
  booking?: {
    id: number;
    customer_id: number;
    provider_id: number;
    status: string;
    vehicle?: {
      id: number;
      registration_number: string;
      make: string;
      model: string;
    };
  };
}

export interface DriverProfile {
  id: number;
  user_id: number;
  full_name: string;
  phone: string;
  provider_id: number;
  kyc_overall_status: string;
  status: "active" | "suspended" | "inactive";
  created_at: string;
  updated_at: string | null;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Get all tasks assigned to the authenticated driver.
 * GET /driver/tasks
 */
export async function getMyTasks(): Promise<DriverTask[]> {
  const { data } = await api.get<DriverTask[]>("/driver/tasks");
  return data;
}

/**
 * Update the status of a driver task.
 * PUT /driver/tasks/{id}/status
 */
export async function updateTaskStatus(
  id: number,
  status: string,
): Promise<DriverTask> {
  const { data } = await api.put<DriverTask>(`/driver/tasks/${id}/status`, {
    status,
  });
  return data;
}

/**
 * Get the authenticated driver's profile.
 * GET /driver/me
 */
export async function getMyProfile(): Promise<DriverProfile> {
  const { data } = await api.get<DriverProfile>("/driver/me");
  return data;
}
