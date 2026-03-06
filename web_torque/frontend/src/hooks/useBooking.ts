import {
  useQuery,
  useMutation,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import {
  getBookings,
  getBooking,
  createBooking,
  cancelBooking,
} from "@/services/bookings";
import type {
  Booking,
  BookingListParams,
  CreateBookingDTO,
  PaginatedResponse,
} from "@/services/bookings";

// ---------------------------------------------------------------------------
// Query keys — centralised for consistent cache invalidation
// ---------------------------------------------------------------------------

export const bookingKeys = {
  all: ["bookings"] as const,
  lists: () => [...bookingKeys.all, "list"] as const,
  list: (params?: BookingListParams) =>
    [...bookingKeys.lists(), params ?? {}] as const,
  details: () => [...bookingKeys.all, "detail"] as const,
  detail: (id: number) => [...bookingKeys.details(), id] as const,
};

// ---------------------------------------------------------------------------
// useBookings — paginated list with optional filters
// ---------------------------------------------------------------------------

export function useBookings(
  params?: BookingListParams,
  options?: Omit<
    UseQueryOptions<PaginatedResponse<Booking>, Error>,
    "queryKey" | "queryFn"
  >,
) {
  return useQuery({
    queryKey: bookingKeys.list(params),
    queryFn: () => getBookings(params),
    ...options,
  });
}

// ---------------------------------------------------------------------------
// useBooking — single booking by ID
// ---------------------------------------------------------------------------

export function useBooking(
  id: number,
  options?: Omit<UseQueryOptions<Booking, Error>, "queryKey" | "queryFn">,
) {
  return useQuery({
    queryKey: bookingKeys.detail(id),
    queryFn: () => getBooking(id),
    enabled: id > 0,
    ...options,
  });
}

// ---------------------------------------------------------------------------
// useCreateBooking — mutation to create a new booking
// ---------------------------------------------------------------------------

export function useCreateBooking() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: CreateBookingDTO) => createBooking(data),
    onSuccess: () => {
      // Invalidate all booking list queries so they refetch
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
    },
  });
}

// ---------------------------------------------------------------------------
// useCancelBooking — mutation to cancel an existing booking
// ---------------------------------------------------------------------------

export function useCancelBooking() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      cancelBooking(id, reason),
    onSuccess: (_data, variables) => {
      // Invalidate the specific booking detail and all lists
      queryClient.invalidateQueries({
        queryKey: bookingKeys.detail(variables.id),
      });
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
    },
  });
}
