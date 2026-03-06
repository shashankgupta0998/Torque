import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { getUnreadCount } from "@/services/notifications";
import { useNotificationStore } from "@/stores/notificationStore";
import { useAuthStore } from "@/stores/authStore";

// ---------------------------------------------------------------------------
// Polls GET /notifications/unread-count every 30 seconds when authenticated.
// Updates notificationStore.unreadCount on each successful fetch.
// ---------------------------------------------------------------------------

const POLL_INTERVAL_MS = 30_000;

export function useNotificationPoll() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const setUnreadCount = useNotificationStore((s) => s.setUnreadCount);

  const query = useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: async () => {
      const response = await getUnreadCount();
      return response.count;
    },
    enabled: isAuthenticated,
    refetchInterval: POLL_INTERVAL_MS,
    refetchIntervalInBackground: false,
    // Stale immediately so it always refetches on window focus
    staleTime: 0,
  });

  // Sync query result into Zustand store
  useEffect(() => {
    if (query.data !== undefined) {
      setUnreadCount(query.data);
    }
  }, [query.data, setUnreadCount]);

  return query;
}
