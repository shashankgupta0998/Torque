import { cn } from '@/lib/utils'

interface Props {
  replies: string[]
  onSelect: (reply: string) => void
  disabled?: boolean
}

export default function QuickReplyBar({ replies, onSelect, disabled }: Props) {
  if (!replies || replies.length === 0) return null

  return (
    <div className="flex flex-wrap gap-2 px-1">
      {replies.map((reply, i) => (
        <button
          key={i}
          type="button"
          onClick={() => onSelect(reply)}
          disabled={disabled}
          className={cn(
            'px-3 py-1.5 rounded-full text-sm font-medium',
            'border border-brand/30 text-brand bg-brand-light',
            'hover:bg-brand hover:text-content-inverse hover:border-brand',
            'transition-colors duration-150',
            'disabled:opacity-50 disabled:cursor-not-allowed',
          )}
        >
          {reply}
        </button>
      ))}
    </div>
  )
}
