import { useEffect, useState, useCallback, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { X, CheckCircle, AlertTriangle, AlertCircle, Info } from 'lucide-react'
import { cn } from '@/lib/utils'

type ToastType = 'success' | 'error' | 'warning' | 'info'

interface ToastItem {
  id: string
  type: ToastType
  message: string
  duration?: number
}

type ToastListener = (toasts: ToastItem[]) => void

let toasts: ToastItem[] = []
const listeners = new Set<ToastListener>()

function notify() {
  listeners.forEach(listener => listener([...toasts]))
}

function addToast(type: ToastType, message: string, duration = 5000): string {
  const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  toasts = [...toasts, { id, type, message, duration }]
  notify()
  return id
}

function removeToast(id: string) {
  toasts = toasts.filter(t => t.id !== id)
  notify()
}

export const toast = {
  success: (message: string, duration?: number) => addToast('success', message, duration),
  error: (message: string, duration?: number) => addToast('error', message, duration),
  warning: (message: string, duration?: number) => addToast('warning', message, duration),
  info: (message: string, duration?: number) => addToast('info', message, duration),
  dismiss: removeToast,
}

export function useToast() {
  return toast
}

const iconMap: Record<ToastType, ReactNode> = {
  success: <CheckCircle className="h-5 w-5 text-success shrink-0" />,
  error: <AlertCircle className="h-5 w-5 text-error shrink-0" />,
  warning: <AlertTriangle className="h-5 w-5 text-warning shrink-0" />,
  info: <Info className="h-5 w-5 text-info shrink-0" />,
}

const bgMap: Record<ToastType, string> = {
  success: 'border-success',
  error: 'border-error',
  warning: 'border-warning',
  info: 'border-info',
}

function ToastItemComponent({ item, onDismiss }: { item: ToastItem; onDismiss: (id: string) => void }) {
  useEffect(() => {
    if (!item.duration) return
    const timer = setTimeout(() => onDismiss(item.id), item.duration)
    return () => clearTimeout(timer)
  }, [item.id, item.duration, onDismiss])

  return (
    <div
      role="alert"
      className={cn(
        'flex items-start gap-3 w-full max-w-sm p-4',
        'bg-surface border-l-4 rounded-lg shadow-lg',
        bgMap[item.type]
      )}
    >
      {iconMap[item.type]}
      <p className="flex-1 text-sm text-content-body">{item.message}</p>
      <button
        type="button"
        onClick={() => onDismiss(item.id)}
        className="shrink-0 p-0.5 text-content-muted hover:text-content-heading transition-colors duration-150"
        aria-label="Dismiss notification"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}

export function ToastContainer() {
  const [items, setItems] = useState<ToastItem[]>([])

  useEffect(() => {
    const listener: ToastListener = (newToasts) => setItems(newToasts)
    listeners.add(listener)
    return () => { listeners.delete(listener) }
  }, [])

  const handleDismiss = useCallback((id: string) => {
    removeToast(id)
  }, [])

  if (items.length === 0) return null

  return createPortal(
    <div
      aria-live="polite"
      aria-label="Notifications"
      className={cn(
        'fixed z-[100] flex flex-col gap-2 pointer-events-none',
        'top-4 right-4 left-4 items-center',
        'md:left-auto md:items-end'
      )}
    >
      {items.map(item => (
        <div key={item.id} className="pointer-events-auto w-full md:w-auto">
          <ToastItemComponent item={item} onDismiss={handleDismiss} />
        </div>
      ))}
    </div>,
    document.body
  )
}
