import { create } from "zustand";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface User {
  id: number;
  phone: string;
  full_name: string;
  email: string | null;
  role: "customer" | "provider_owner" | "provider_pricing_manager" | "provider_operations_manager" | "driver" | "admin";
  kyc_status: "pending" | "verified" | "rejected";
  status: "active" | "suspended" | "inactive";
  provider_id: number | null;
  must_change_password: boolean;
  created_at: string;
  updated_at: string | null;
}

export interface AuthTokens {
  access_token: string;
  refresh_token: string;
}

// ---------------------------------------------------------------------------
// Store shape
// ---------------------------------------------------------------------------

interface AuthState {
  user: User | null;
  accessToken: string | null;
  refreshToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;

  setAuth: (user: User, tokens: AuthTokens) => void;
  clearAuth: () => void;
  setUser: (user: User) => void;
  setLoading: (loading: boolean) => void;
}

// ---------------------------------------------------------------------------
// localStorage helpers
// ---------------------------------------------------------------------------

const STORAGE_KEYS = {
  ACCESS_TOKEN: "torqe_access_token",
  REFRESH_TOKEN: "torqe_refresh_token",
  USER: "torqe_user",
} as const;

function loadFromStorage(): {
  user: User | null;
  accessToken: string | null;
  refreshToken: string | null;
} {
  try {
    const accessToken = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
    const refreshToken = localStorage.getItem(STORAGE_KEYS.REFRESH_TOKEN);
    const userRaw = localStorage.getItem(STORAGE_KEYS.USER);
    const user = userRaw ? (JSON.parse(userRaw) as User) : null;
    return { user, accessToken, refreshToken };
  } catch {
    return { user: null, accessToken: null, refreshToken: null };
  }
}

function persistToStorage(
  user: User | null,
  accessToken: string | null,
  refreshToken: string | null,
): void {
  try {
    if (accessToken) {
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, accessToken);
    } else {
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
    }

    if (refreshToken) {
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, refreshToken);
    } else {
      localStorage.removeItem(STORAGE_KEYS.REFRESH_TOKEN);
    }

    if (user) {
      localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user));
    } else {
      localStorage.removeItem(STORAGE_KEYS.USER);
    }
  } catch {
    // localStorage may be unavailable (e.g. private browsing quota exceeded)
  }
}

function clearStorage(): void {
  try {
    localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
    localStorage.removeItem(STORAGE_KEYS.REFRESH_TOKEN);
    localStorage.removeItem(STORAGE_KEYS.USER);
  } catch {
    // noop
  }
}

// ---------------------------------------------------------------------------
// Store
// ---------------------------------------------------------------------------

const initialState = loadFromStorage();

export const useAuthStore = create<AuthState>((set) => ({
  user: initialState.user,
  accessToken: initialState.accessToken,
  refreshToken: initialState.refreshToken,
  isAuthenticated: !!initialState.accessToken,
  isLoading: false,

  setAuth: (user, tokens) => {
    persistToStorage(user, tokens.access_token, tokens.refresh_token);
    set({
      user,
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
      isAuthenticated: true,
    });
  },

  clearAuth: () => {
    clearStorage();
    set({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
    });
  },

  setUser: (user) => {
    persistToStorage(user, null, null);
    // only update the user key in storage, not tokens
    try {
      localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user));
    } catch {
      // noop
    }
    set({ user });
  },

  setLoading: (isLoading) => set({ isLoading }),
}));
