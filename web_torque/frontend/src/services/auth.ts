import api from "@/services/api";
import type { User } from "@/stores/authStore";

// ---------------------------------------------------------------------------
// DTOs
// ---------------------------------------------------------------------------

export interface RegisterDTO {
  name: string;
  email: string;
  phone: string;
  password: string;
}

interface BackendUser {
  id: number;
  name: string;
  email: string | null;
  role: string;
  status: string;
  provider_id?: number | null;
  kyc_status?: string | null;
  must_change_password?: boolean;
  created_at: string;
}

interface BackendLoginResponse {
  access_token: string;
  refresh_token: string;
  user: BackendUser;
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  user: User;
}

function mapBackendUser(u: BackendUser): User {
  return {
    id: u.id,
    phone: '',
    full_name: u.name,
    email: u.email,
    role: u.role as User['role'],
    kyc_status: (u.kyc_status ?? 'pending') as User['kyc_status'],
    status: (u.status ?? 'active') as User['status'],
    provider_id: u.provider_id ?? null,
    must_change_password: u.must_change_password ?? false,
    created_at: u.created_at,
    updated_at: null,
  };
}

export interface RefreshTokenResponse {
  access_token: string;
  refresh_token: string;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Authenticate with email + password.
 * POST /auth/login
 */
export async function login(
  email: string,
  password: string,
): Promise<LoginResponse> {
  const { data } = await api.post<BackendLoginResponse>("/auth/login", {
    email,
    password,
  });
  return { ...data, user: mapBackendUser(data.user) };
}

/**
 * Register a new user account.
 * POST /auth/register
 */
export async function register(payload: RegisterDTO): Promise<LoginResponse> {
  const { data } = await api.post<BackendLoginResponse>("/auth/register", payload);
  return { ...data, user: mapBackendUser(data.user) };
}

/**
 * Refresh the access token using a refresh token.
 * POST /auth/refresh
 */
export async function refreshToken(
  refresh_token: string,
): Promise<RefreshTokenResponse> {
  const { data } = await api.post<RefreshTokenResponse>("/auth/refresh", {
    refresh_token,
  });
  return data;
}

/**
 * Clear tokens locally. No server-side invalidation in v1.0.
 */
export function logout(): void {
  // The caller (authStore.clearAuth) handles localStorage cleanup.
  // This function is provided for symmetry and future server-side logout.
}

/**
 * Get the currently authenticated user's profile.
 * GET /auth/me
 */
export async function getMe(): Promise<User> {
  const { data } = await api.get<BackendUser>("/auth/me");
  return mapBackendUser(data);
}
