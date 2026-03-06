/**
 * WhyTheseResults — MOD-022, §4 + §11.
 *
 * Collapsible accordion, collapsed by default.
 * Shows the LLM-generated reasoning for the search results.
 *
 * AC-AISEARCH-009: Collapsed by default, only when show_reasoning = true.
 */

import { useState } from 'react'
import { ChevronDown, ChevronRight, Sparkles } from 'lucide-react'

interface Props {
  reasoning: string
}

export default function WhyTheseResults({ reasoning }: Props) {
  const [expanded, setExpanded] = useState(false)

  return (
    <div className="bg-surface border border-border rounded-lg overflow-hidden">
      <button
        type="button"
        className="w-full flex items-center gap-2 px-4 py-3 text-left hover:bg-surface-raised transition-colors"
        onClick={() => setExpanded(!expanded)}
      >
        {expanded ? (
          <ChevronDown className="h-4 w-4 text-brand" />
        ) : (
          <ChevronRight className="h-4 w-4 text-brand" />
        )}
        <Sparkles className="h-4 w-4 text-brand" />
        <span className="text-sm font-medium text-content-heading">
          Why these results?
        </span>
      </button>

      {expanded && (
        <div className="px-4 pb-4">
          <p className="text-sm text-content-secondary leading-relaxed">
            {reasoning}
          </p>
        </div>
      )}
    </div>
  )
}
