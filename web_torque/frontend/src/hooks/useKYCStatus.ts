import { useQuery } from "@tanstack/react-query";
import { getKYCStatus } from "@/services/kyc";
import type { KYCStatusResponse } from "@/services/kyc";

// ---------------------------------------------------------------------------
// Polls GET /kyc/status every 5 seconds during KYC onboarding until the
// status changes from "pending". Returns { kycStatus, isPolling }.
// ---------------------------------------------------------------------------

const KYC_POLL_INTERVAL_MS = 5_000;

interface UseKYCStatusResult {
  kycStatus: KYCStatusResponse | undefined;
  isPolling: boolean;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
}

export function useKYCStatus(): UseKYCStatusResult {
  const query = useQuery({
    queryKey: ["kyc", "status"],
    queryFn: getKYCStatus,
    refetchInterval: (query) => {
      // Stop polling once status is no longer "pending"
      const status = query.state.data?.kyc_status;
      if (status && status !== "pending") {
        return false;
      }
      return KYC_POLL_INTERVAL_MS;
    },
    refetchIntervalInBackground: false,
    staleTime: 0,
  });

  const isPending = query.data?.kyc_status === "pending";

  return {
    kycStatus: query.data,
    isPolling: isPending && !query.isError,
    isLoading: query.isLoading,
    isError: query.isError,
    error: query.error,
  };
}
