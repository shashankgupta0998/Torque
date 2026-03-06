import { cn } from '@/lib/utils'

type SkeletonVariant = 'text' | 'card' | 'avatar' | 'table-row'

interface SkeletonProps {
  variant?: SkeletonVariant
  className?: string
  lines?: number
}

const BASE = 'bg-surface-subtle animate-pulse'

export function Skeleton({ variant = 'text', className, lines = 1 }: SkeletonProps) {
  switch (variant) {
    case 'text':
      return (
        <div className={cn('space-y-2', className)}>
          {Array.from({ length: lines }).map((_, i) => (
            <div
              key={i}
              className={cn(
                BASE,
                'h-4 rounded-md',
                i === lines - 1 && lines > 1 ? 'w-3/4' : 'w-full'
              )}
            />
          ))}
        </div>
      )

    case 'card':
      return (
        <div className={cn(BASE, 'rounded-lg h-32 w-full', className)} />
      )

    case 'avatar':
      return (
        <div className={cn(BASE, 'rounded-full h-10 w-10 shrink-0', className)} />
      )

    case 'table-row':
      return (
        <div className={cn('flex items-center gap-4 py-3', className)}>
          <div className={cn(BASE, 'h-4 w-16 rounded-md')} />
          <div className={cn(BASE, 'h-4 flex-1 rounded-md')} />
          <div className={cn(BASE, 'h-4 w-24 rounded-md')} />
          <div className={cn(BASE, 'h-4 w-20 rounded-md')} />
        </div>
      )

    default:
      return <div className={cn(BASE, 'h-4 rounded-md', className)} />
  }
}

export function SkeletonList({ count = 3, variant = 'card' }: { count?: number; variant?: SkeletonVariant }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: count }).map((_, i) => (
        <Skeleton key={i} variant={variant} />
      ))}
    </div>
  )
}
