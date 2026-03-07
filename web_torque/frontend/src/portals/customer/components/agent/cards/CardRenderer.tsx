import type { AgentCard } from '@/services/agent'
import SymptomCard from './SymptomCard'
import VehicleHealthCard from './VehicleHealthCard'
import WarningLightCard from './WarningLightCard'
import BookingHistoryCard from './BookingHistoryCard'
import ServiceSummaryCard from './ServiceSummaryCard'

interface Props {
  card: AgentCard
}

export default function CardRenderer({ card }: Props) {
  switch (card.type) {
    case 'symptom_card':
      return <SymptomCard card={card as any} />
    case 'vehicle_health_card':
      return <VehicleHealthCard card={card as any} />
    case 'warning_light_card':
      return <WarningLightCard card={card as any} />
    case 'booking_history_card':
      return <BookingHistoryCard card={card as any} />
    case 'service_summary_card':
      return <ServiceSummaryCard card={card as any} />
    default:
      return null
  }
}
