import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type CustomerKYCStatus = "pending" | "verified" | "rejected";

export type DriverKYCOverallStatus =
  | "not_started"
  | "aadhaar_verified"
  | "dl_verified"
  | "police_pending"
  | "cleared"
  | "rejected";

export interface KYCStatusResponse {
  kyc_status: CustomerKYCStatus;
  aadhaar_verified: boolean;
  verified_at: string | null;
}

export interface AadhaarInitiateResponse {
  consent_url: string;
  session_id: string;
}

export interface AadhaarVerifyResponse {
  kyc_status: CustomerKYCStatus;
  verified_at: string | null;
}

export interface DriverDLInitiateResponse {
  request_id: string;
  message: string;
  dl_status: string;
}

export interface PoliceVerificationDTO {
  full_name: string;
  father_name: string;
  address: string;
  city: string;
  state: string;
  pincode: string;
}

export interface PoliceVerificationResponse {
  request_id: string;
  status: string;
  message: string;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Initiate Aadhaar-based KYC. Triggers an OTP to the customer's Aadhaar-linked mobile.
 * POST /kyc/aadhaar/initiate
 */
export async function initiateAadhaarKYC(
  aadhaar_number: string,
): Promise<AadhaarInitiateResponse> {
  const { data } = await api.post<AadhaarInitiateResponse>(
    "/kyc/aadhaar/initiate",
    { aadhaar_number },
  );
  return data;
}

/**
 * Verify the OTP sent during Aadhaar KYC initiation.
 * POST /kyc/aadhaar/verify
 */
export async function verifyAadhaarOTP(
  session_id: string,
  otp: string,
): Promise<AadhaarVerifyResponse> {
  const { data } = await api.post<AadhaarVerifyResponse>(
    "/kyc/aadhaar/verify",
    { session_id, otp },
  );
  return data;
}

/**
 * Get the current KYC status for the authenticated user.
 * GET /kyc/status
 */
export async function getKYCStatus(): Promise<KYCStatusResponse> {
  const { data } = await api.get<KYCStatusResponse>("/kyc/status");
  return data;
}

/**
 * Initiate driving licence verification for a driver.
 * POST /kyc/dl/initiate
 */
export async function initiateDriverDL(
  dl_number: string,
  dob: string,
): Promise<DriverDLInitiateResponse> {
  const { data } = await api.post<DriverDLInitiateResponse>(
    "/kyc/dl/initiate",
    { dl_number, dob },
  );
  return data;
}

/**
 * Initiate police verification for a driver.
 * POST /kyc/police-verification/initiate
 */
export async function initiatePoliceVerification(
  payload: PoliceVerificationDTO,
): Promise<PoliceVerificationResponse> {
  const { data } = await api.post<PoliceVerificationResponse>(
    "/kyc/police-verification/initiate",
    payload,
  );
  return data;
}
