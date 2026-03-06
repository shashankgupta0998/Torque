import {
  useQuery,
  type UseQueryOptions,
} from "@tanstack/react-query";
import {
  searchProviders,
  getProvider,
  getProviderServices,
} from "@/services/providers";
import type {
  ProviderSummary,
  ProviderDetail,
  ProviderService,
  SearchProvidersParams,
} from "@/services/providers";
import type { PaginatedResponse } from "@/services/bookings";

// ---------------------------------------------------------------------------
// Query keys — centralised for consistent cache invalidation
// ---------------------------------------------------------------------------

export const providerKeys = {
  all: ["providers"] as const,
  searches: () => [...providerKeys.all, "search"] as const,
  search: (params: SearchProvidersParams) =>
    [...providerKeys.searches(), params] as const,
  details: () => [...providerKeys.all, "detail"] as const,
  detail: (id: number) => [...providerKeys.details(), id] as const,
  services: (id: number) =>
    [...providerKeys.all, "services", id] as const,
};

// ---------------------------------------------------------------------------
// useSearchProviders — paginated search with city + filters
// ---------------------------------------------------------------------------

export function useSearchProviders(
  params: SearchProvidersParams,
  options?: Omit<
    UseQueryOptions<PaginatedResponse<ProviderSummary>, Error>,
    "queryKey" | "queryFn"
  >,
) {
  return useQuery({
    queryKey: providerKeys.search(params),
    queryFn: () => searchProviders(params),
    // Only run when city is provided (required param)
    enabled: !!params.city,
    ...options,
  });
}

// ---------------------------------------------------------------------------
// useProvider — single provider detail
// ---------------------------------------------------------------------------

export function useProvider(
  id: number,
  options?: Omit<
    UseQueryOptions<ProviderDetail, Error>,
    "queryKey" | "queryFn"
  >,
) {
  return useQuery({
    queryKey: providerKeys.detail(id),
    queryFn: () => getProvider(id),
    enabled: id > 0,
    ...options,
  });
}

// ---------------------------------------------------------------------------
// useProviderServices — services offered by a provider
// ---------------------------------------------------------------------------

export function useProviderServices(
  id: number,
  options?: Omit<
    UseQueryOptions<ProviderService[], Error>,
    "queryKey" | "queryFn"
  >,
) {
  return useQuery({
    queryKey: providerKeys.services(id),
    queryFn: () => getProviderServices(id),
    enabled: id > 0,
    ...options,
  });
}
