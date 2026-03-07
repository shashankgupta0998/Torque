import { useState, useRef, useEffect, useCallback } from 'react'
import { Send, X, RotateCcw, Car } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { AgentMessage } from '@/services/agent'
import { sendMessage, endSession } from '@/services/agent'
import MessageBubble from './MessageBubble'
import QuickReplyBar from './QuickReplyBar'
import TypingIndicator from './TypingIndicator'

interface Props {
  onClose: () => void
}

export default function AgentPanel({ onClose }: Props) {
  const [messages, setMessages] = useState<AgentMessage[]>([])
  const [inputValue, setInputValue] = useState('')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [quickReplies, setQuickReplies] = useState<string[] | null>(null)

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Auto-scroll to bottom when new messages arrive
  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => {
    scrollToBottom()
  }, [messages, isLoading, scrollToBottom])

  // Focus input on mount
  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  const handleSend = async (text?: string) => {
    const messageText = text || inputValue.trim()
    if (!messageText || isLoading) return

    setError(null)
    setInputValue('')
    setQuickReplies(null)

    // Add user message to UI immediately
    const userMessage: AgentMessage = {
      role: 'user',
      content: messageText,
      ts: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, userMessage])
    setIsLoading(true)

    try {
      const response = await sendMessage(messageText, sessionId)
      setSessionId(response.session_id)

      // Add assistant response
      const assistantMessage: AgentMessage = {
        role: 'assistant',
        content: response.reply,
        card: response.card,
        quick_replies: response.quick_replies,
        ts: new Date().toISOString(),
      }
      setMessages((prev) => [...prev, assistantMessage])
      setQuickReplies(response.quick_replies)
    } catch (err: any) {
      const errMsg =
        err?.response?.data?.detail ||
        err?.message ||
        'Failed to send message. Please try again.'
      setError(errMsg)
    } finally {
      setIsLoading(false)
      inputRef.current?.focus()
    }
  }

  const handleQuickReply = (reply: string) => {
    handleSend(reply)
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const handleNewChat = async () => {
    if (sessionId) {
      try {
        await endSession(sessionId)
      } catch {
        // Silently ignore — session may already be ended
      }
    }
    setMessages([])
    setSessionId(null)
    setQuickReplies(null)
    setError(null)
    inputRef.current?.focus()
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-end md:items-stretch">
      {/* Backdrop — mobile only */}
      <div
        className="fixed inset-0 bg-black/40 md:hidden"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Panel */}
      <div
        className={cn(
          'relative z-50 flex flex-col',
          'bg-surface border-l border-border shadow-xl',
          // Mobile: full-width bottom sheet
          'w-full h-[85vh] rounded-t-2xl',
          // Desktop: fixed-width right panel
          'md:w-[400px] md:h-full md:rounded-none',
          'md:fixed md:inset-y-0 md:right-0',
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-border shrink-0">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-full bg-brand flex items-center justify-center">
              <Car className="h-4 w-4 text-content-inverse" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-content-heading">
                Vehicle Assistant
              </h3>
              <p className="text-xs text-content-muted">
                {sessionId ? 'Active session' : 'Start a conversation'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1">
            {sessionId && (
              <button
                type="button"
                onClick={handleNewChat}
                className="p-1.5 rounded-md text-content-muted hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
                title="New conversation"
              >
                <RotateCcw className="h-4 w-4" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-content-muted hover:text-content-heading hover:bg-surface-subtle transition-colors duration-150"
              aria-label="Close chat"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Messages area */}
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
          {messages.length === 0 && !isLoading && (
            <div className="flex flex-col items-center justify-center h-full text-center px-4">
              <div className="h-14 w-14 rounded-full bg-brand-light flex items-center justify-center mb-3">
                <Car className="h-7 w-7 text-brand" />
              </div>
              <h4 className="text-base font-semibold text-content-heading">
                Vehicle Maintenance Assistant
              </h4>
              <p className="text-sm text-content-secondary mt-1 max-w-[280px]">
                Ask me about vehicle symptoms, service intervals, warning lights, or maintenance advice.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {[
                  'My car is making a noise',
                  'When is my next service due?',
                  'What does a warning light mean?',
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => handleSend(suggestion)}
                    className={cn(
                      'px-3 py-1.5 rounded-full text-xs font-medium',
                      'border border-brand/30 text-brand bg-brand-light',
                      'hover:bg-brand hover:text-content-inverse hover:border-brand',
                      'transition-colors duration-150',
                    )}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <MessageBubble key={i} message={msg} />
          ))}

          {isLoading && <TypingIndicator />}

          {error && (
            <div className="flex justify-center">
              <p className="text-xs text-error bg-red-50 dark:bg-red-950/30 px-3 py-1.5 rounded-full">
                {error}
              </p>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Quick replies */}
        {quickReplies && quickReplies.length > 0 && !isLoading && (
          <div className="px-4 py-2 border-t border-border shrink-0">
            <QuickReplyBar
              replies={quickReplies}
              onSelect={handleQuickReply}
              disabled={isLoading}
            />
          </div>
        )}

        {/* Input area */}
        <div className="px-4 py-3 border-t border-border shrink-0">
          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about your vehicle..."
              rows={1}
              className={cn(
                'flex-1 resize-none rounded-xl border border-border bg-surface-subtle',
                'px-3.5 py-2.5 text-sm text-content-body placeholder:text-content-muted',
                'focus:outline-none focus:ring-2 focus:ring-brand/50 focus:border-brand',
                'transition-colors duration-150',
                'max-h-[120px]',
              )}
              style={{
                height: 'auto',
                minHeight: '40px',
              }}
              onInput={(e) => {
                const target = e.target as HTMLTextAreaElement
                target.style.height = 'auto'
                target.style.height = Math.min(target.scrollHeight, 120) + 'px'
              }}
            />
            <button
              type="button"
              onClick={() => handleSend()}
              disabled={!inputValue.trim() || isLoading}
              className={cn(
                'p-2.5 rounded-xl shrink-0',
                'bg-brand text-content-inverse',
                'hover:bg-brand-hover',
                'disabled:opacity-40 disabled:cursor-not-allowed',
                'transition-colors duration-150',
              )}
              aria-label="Send message"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
