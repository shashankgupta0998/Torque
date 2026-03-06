/**
 * AnalysingLoader — MOD-022, §11.
 *
 * Skeleton provider cards (3 ghost cards) with animated status line
 * that cycles through analysis messages.
 *
 * AC-AISEARCH-010: Must appear within 200ms and cycle through 2+ messages.
 */

import { useState, useEffect } from 'react'
import { Skeleton } from '@/design-system'

const MESSAGES = [
  'Researching your vehicle issue...',
  'Checking specialist reviews...',
  'Finding best matches near you...',
  'Analysing service options...',
]

export default function AnalysingLoader() {
  const [messageIdx, setMessageIdx] = useState(0)

  useEffect(() => {
    const interval = setInterval(() => {
      setMessageIdx((prev) => (prev + 1) % MESSAGES.length)
    }, 2000)
    return () => clearInterval(interval)
  }, [])

  return (
    <div className="space-y-4">
      {/* Animated status line */}
      <div className="flex items-center gap-3 py-2">
        <div className="h-5 w-5 border-2 border-brand border-t-transparent rounded-full animate-spin" />
        <p className="text-sm font-medium text-brand animate-pulse">
          {MESSAGES[messageIdx]}
        </p>
      </div>

      {/* 3 ghost cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="bg-surface border border-border rounded-lg p-4 space-y-3">
            <div className="space-y-2">
              <Skeleton variant="text" lines={1} />
              <div className="flex gap-2">
                <div className="h-3 w-16 bg-surface-input rounded animate-pulse" />
                <div className="h-3 w-12 bg-surface-input rounded animate-pulse" />
              </div>
            </div>
            <Skeleton variant="text" lines={2} />
            <div className="flex gap-2">
              <div className="h-6 w-20 bg-surface-input rounded-full animate-pulse" />
              <div className="h-6 w-16 bg-surface-input rounded-full animate-pulse" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
