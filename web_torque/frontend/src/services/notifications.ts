import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface Notification {
  id: number;
  user_id: number;
  type: string;
  title: string;
  message: string;
  is_read: boolean;
  meta: Record<string, unknown> | null;
  created_at: string;
}

export interface NotificationListParams {
  page?: number;
  limit?: number;
}

export interface PaginatedNotifications {
  items: Notification[];
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface UnreadCountResponse {
  count: number;
}

// ---------------------------------------------------------------------------
// Service functions
// ---------------------------------------------------------------------------

/**
 * Get paginated notifications for the authenticated user.
 * GET /notifications
 */
export async function getNotifications(
  params?: NotificationListParams,
): Promise<PaginatedNotifications> {
  const { data } = await api.get<PaginatedNotifications>("/notifications", {
    params,
  });
  return data;
}

/**
 * Get the count of unread notifications.
 * GET /notifications/unread-count
 */
export async function getUnreadCount(): Promise<UnreadCountResponse> {
  const { data } = await api.get<UnreadCountResponse>(
    "/notifications/unread-count",
  );
  return data;
}

/**
 * Mark a single notification as read.
 * PUT /notifications/{id}/read
 */
export async function markAsRead(id: number): Promise<void> {
  await api.put(`/notifications/${id}/read`);
}

/**
 * Mark all notifications as read.
 * PUT /notifications/read-all
 */
export async function markAllRead(): Promise<void> {
  await api.put("/notifications/read-all");
}
