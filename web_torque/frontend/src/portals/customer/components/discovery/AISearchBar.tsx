/**
 * AISearchBar — MOD-022, §11.
 *
 * Replaces the entire search bar + filter chips on Provider Discovery page.
 * Single text input with submit.
 *
 * Placeholder: "What's wrong with your car? Or search by service..."
 */

import { useState } from 'react'
import { Button } from '@/design-system'
import { Search, Sparkles } from 'lucide-react'

interface Props {
  onSearch: (query: string) => void
  isLoading?: boolean
  initialQuery?: string
}

export default function AISearchBar({ onSearch, isLoading, initialQuery = '' }: Props) {
  const [query, setQuery] = useState(initialQuery)

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (query.trim().length >= 2) {
      onSearch(query.trim())
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex gap-2">
      <div className="relative flex-1">
        <Sparkles className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-brand" />
        <input
          type="text"
          placeholder="What's wrong with your car? Or search by service..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          disabled={isLoading}
          className="w-full pl-10 pr-3 py-2.5 rounded-lg text-sm bg-surface-input text-content-body border border-border placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-brand focus:border-brand transition-colors duration-150 disabled:opacity-60"
        />
      </div>
      <Button
        type="submit"
        disabled={query.trim().length < 2 || isLoading}
      >
        <Search className="h-4 w-4 sm:mr-1.5" />
        <span className="hidden sm:inline">Search</span>
      </Button>
    </form>
  )
}
