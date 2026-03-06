import { type ReactNode } from 'react'
import { Inbox } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button } from './Button'

interface EmptyStateAction {
  label: string
  href?: string
  onClick?: () => void
}

interface EmptyStateProps {
  icon?: ReactNode
  title: string
  description?: string
  action?: EmptyStateAction
  className?: string
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center py-12 px-6 text-center',
        className
      )}
    >
      <div className="flex items-center justify-center w-14 h-14 rounded-full bg-surface-subtle mb-4">
        {icon || <Inbox className="h-7 w-7 text-content-muted" />}
      </div>

      <h3 className="text-lg font-semibold text-content-heading mb-1">
        {title}
      </h3>

      {description && (
        <p className="text-sm text-content-secondary max-w-sm mb-4">
          {description}
        </p>
      )}

      {action && (
        action.href ? (
          <a href={action.href}>
            <Button variant="primary" size="sm">
              {action.label}
            </Button>
          </a>
        ) : (
          <Button variant="primary" size="sm" onClick={action.onClick}>
            {action.label}
          </Button>
        )
      )}
    </div>
  )
}
