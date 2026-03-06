/**
 * AIProviderCard — MOD-022, §5 + §11.
 *
 * Updated provider card with optional AI summary line.
 * Summary shown only when has_ai_summary = true.
 * Displayed in italic, muted color below rating.
 */

import { useNavigate } from 'react-router-dom'
import { Card, Badge } from '@/design-system'
import { MapPin, Star, Sparkles } from 'lucide-react'
import type { AISearchProviderItem } from '@/services/providers'

interface Props {
  provider: AISearchProviderItem
}

export default function AIProviderCard({ provider }: Props) {
  const navigate = useNavigate()

  return (
    <Card
      interactive
      className="p-4 cursor-pointer"
      onClick={() => navigate(`/customer/providers/${provider.id}`)}
    >
      <div className="space-y-3">
        {/* Name + location */}
        <div>
          <p className="text-sm font-semibold text-content-heading truncate">
            {provider.name}
          </p>
          <div className="flex items-center gap-1 mt-1">
            <MapPin className="h-3.5 w-3.5 text-content-muted" />
            {provider.distance_km != null && (
              <span className="text-xs text-content-secondary">
                {provider.distance_km.toFixed(1)} km away
              </span>
            )}
          </div>
        </div>

        {/* Rating */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1">
            <Star className="h-4 w-4 fill-warning text-warning" />
            <span className="text-sm font-medium text-content-heading">
              {provider.rating ? provider.rating.toFixed(1) : 'New'}
            </span>
          </div>
        </div>

        {/* AI Summary — §5 rules */}
        {provider.has_ai_summary && provider.ai_summary && (
          <div className="flex items-start gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-brand mt-0.5 shrink-0" />
            <p className="text-xs italic text-content-secondary leading-relaxed">
              {provider.ai_summary}
            </p>
          </div>
        )}

        {/* Services */}
        {provider.services.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {provider.services.slice(0, 3).map((svc) => (
              <Badge key={svc} variant="default">
                {svc}
              </Badge>
            ))}
            {provider.services.length > 3 && (
              <Badge variant="default">+{provider.services.length - 3}</Badge>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
