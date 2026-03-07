import { cn } from '@/lib/utils'
import type { AgentMessage } from '@/services/agent'
import CardRenderer from './cards/CardRenderer'

interface Props {
  message: AgentMessage
}

export default function MessageBubble({ message }: Props) {
  const isUser = message.role === 'user'

  return (
    <div className={cn('flex', isUser ? 'justify-end' : 'justify-start')}>
      <div className={cn('flex items-start gap-2 max-w-[85%]', isUser && 'flex-row-reverse')}>
        {/* Avatar */}
        {!isUser && (
          <div className="h-7 w-7 rounded-full bg-brand flex items-center justify-center shrink-0">
            <span className="text-xs font-bold text-content-inverse">T</span>
          </div>
        )}

        {/* Bubble + Card */}
        <div className={cn('space-y-2', isUser ? 'items-end' : 'items-start')}>
          {/* Text bubble */}
          {message.content && (
            <div
              className={cn(
                'rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed',
                isUser
                  ? 'bg-brand text-content-inverse rounded-tr-sm'
                  : 'bg-surface-subtle text-content-body rounded-tl-sm',
              )}
            >
              {message.content.split('\n').map((line, i) => (
                <span key={i}>
                  {line}
                  {i < message.content.split('\n').length - 1 && <br />}
                </span>
              ))}
            </div>
          )}

          {/* Rich card */}
          {message.card && <CardRenderer card={message.card} />}
        </div>
      </div>
    </div>
  )
}
