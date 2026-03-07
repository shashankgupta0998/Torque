import { cn } from '@/lib/utils'

export default function TypingIndicator() {
  return (
    <div className="flex items-start gap-2 max-w-[85%]">
      <div className="h-7 w-7 rounded-full bg-brand flex items-center justify-center shrink-0">
        <span className="text-xs font-bold text-content-inverse">T</span>
      </div>
      <div className="bg-surface-subtle rounded-2xl rounded-tl-sm px-4 py-3">
        <div className="flex items-center gap-1">
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className={cn(
                'h-1.5 w-1.5 rounded-full bg-content-muted',
                'animate-bounce',
              )}
              style={{ animationDelay: `${i * 150}ms` }}
            />
          ))}
        </div>
      </div>
    </div>
  )
}
