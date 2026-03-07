/**
 * AgentWidget — MOD-023B (TASK-V1.1-020)
 *
 * Floating action button (FAB) that opens the vehicle maintenance
 * assistant chat panel. Rendered inside CustomerLayout on every page.
 */
import { useState } from 'react'
import { MessageCircle } from 'lucide-react'
import { cn } from '@/lib/utils'
import AgentPanel from './AgentPanel'

export default function AgentWidget() {
  const [isOpen, setIsOpen] = useState(false)

  return (
    <>
      {/* Floating Action Button */}
      {!isOpen && (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className={cn(
            'fixed z-40',
            // Position: bottom-right, above mobile tab bar
            'bottom-20 right-4 md:bottom-6 md:right-6',
            'h-14 w-14 rounded-full',
            'bg-brand text-content-inverse shadow-lg',
            'hover:bg-brand-hover hover:shadow-xl',
            'transition-all duration-200',
            'flex items-center justify-center',
            'focus:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2',
          )}
          aria-label="Open vehicle assistant"
        >
          <MessageCircle className="h-6 w-6" />
        </button>
      )}

      {/* Chat Panel */}
      {isOpen && <AgentPanel onClose={() => setIsOpen(false)} />}
    </>
  )
}
