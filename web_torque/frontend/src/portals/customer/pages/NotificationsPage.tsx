import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Bell,
  CheckCheck,
  Calendar,
  CreditCard,
  Wrench,
  MessageSquare,
  AlertTriangle,
  Info,
} from 'lucide-react'
import {
  Button,
  Card,
  Skeleton,
  EmptyState,
} from '@/design-system'
import {
  getNotifications,
  markAsRead,
  markAllRead,
} from '@/services/notifications'
import { useNotificationStore } from '@/stores/notificationStore'
import { cn } from '@/lib/utils'
import { formatDistanceToNow } from 'date-fns'

function getNotificationIcon(type: string) {
  switch (type) {
    case 'booking_created':
    case 'booking_accepted':
    case 'booking_ready':
    case 'booking_completed':
    case 'booking_cancelled':
    case 'booking_auto_cancelled':
      return <Calendar className="h-5 w-5" />
    case 'payment_captured':
    case 'refund_processed':
      return <CreditCard className="h-5 w-5" />
    case 'updated_quote_sent':
    case 'updated_quote_approved':
    case 'updated_quote_rejected':
      return <Wrench className="h-5 w-5" />
    case 'review_received':
      return <MessageSquare className="h-5 w-5" />
    case 'kyc_verified':
    case 'kyc_rejected':
      return <AlertTriangle className="h-5 w-5" />
    default:
      return <Info className="h-5 w-5" />
  }
}

export default function NotificationsPage() {
  const queryClient = useQueryClient()
  const setUnreadCount = useNotificationStore((s) => s.setUnreadCount)
  const [page, setPage] = useState(1)

  const { data, isLoading } = useQuery({
    queryKey: ['notifications', page],
    queryFn: () => getNotifications({ page, limit: 20 }),
  })

  const markReadMutation = useMutation({
    mutationFn: (id: number) => markAsRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
      queryClient.invalidateQueries({ queryKey: ['notifications', 'unread-count'] })
    },
  })

  const markAllMutation = useMutation({
    mutationFn: markAllRead,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
      queryClient.invalidateQueries({ queryKey: ['notifications', 'unread-count'] })
      setUnreadCount(0)
    },
  })

  const notifications = data?.items ?? []
  const totalPages = data?.pages ?? 1
  const hasUnread = notifications.some((n) => !n.is_read)

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-content-heading">Notifications</h1>
        </div>
        <div className="space-y-2">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="bg-surface border border-border rounded-lg p-4">
              <Skeleton variant="text" lines={2} />
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-content-heading">Notifications</h1>
        {hasUnread && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => markAllMutation.mutate()}
            loading={markAllMutation.isPending}
          >
            <CheckCheck className="h-4 w-4 mr-1" />
            Mark all read
          </Button>
        )}
      </div>

      {notifications.length === 0 ? (
        <EmptyState
          icon={<Bell className="h-7 w-7 text-content-muted" />}
          title="No notifications"
          description="You're all caught up. Notifications will appear here."
        />
      ) : (
        <div className="space-y-2">
          {notifications.map((notification) => (
            <Card
              key={notification.id}
              className={cn(
                'p-4 flex items-start gap-3 transition-colors duration-150',
                !notification.is_read && 'bg-brand-light/30',
              )}
            >
              <div
                className={cn(
                  'flex items-center justify-center h-10 w-10 rounded-full shrink-0',
                  notification.is_read
                    ? 'bg-surface-subtle text-content-muted'
                    : 'bg-brand-light text-brand',
                )}
              >
                {getNotificationIcon(notification.type)}
              </div>

              <div className="flex-1 min-w-0">
                <p
                  className={cn(
                    'text-sm',
                    notification.is_read ? 'text-content-secondary' : 'text-content-heading font-medium',
                  )}
                >
                  {notification.title}
                </p>
                <p className="text-sm text-content-secondary mt-0.5">
                  {notification.message}
                </p>
                <p className="text-xs text-content-muted mt-1">
                  {formatDistanceToNow(new Date(notification.created_at), { addSuffix: true })}
                </p>
              </div>

              {!notification.is_read && (
                <button
                  type="button"
                  onClick={() => markReadMutation.mutate(notification.id)}
                  className="shrink-0 p-1.5 rounded-md text-content-muted hover:text-brand hover:bg-surface-subtle transition-colors duration-150"
                  aria-label="Mark as read"
                >
                  <CheckCheck className="h-4 w-4" />
                </button>
              )}
            </Card>
          ))}
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 pt-4">
          <Button
            variant="ghost"
            size="sm"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            Previous
          </Button>
          <span className="text-sm text-content-secondary">
            Page {page} of {totalPages}
          </span>
          <Button
            variant="ghost"
            size="sm"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  )
}
