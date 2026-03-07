/**
 * Agent service — MOD-023B (TASK-V1.1-020)
 *
 * API functions for the vehicle maintenance chatbot.
 */
import api from "@/services/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface AgentMessage {
  role: "user" | "assistant";
  content: string;
  card?: AgentCard | null;
  quick_replies?: string[] | null;
  ts?: string;
}

export type CardType =
  | "symptom_card"
  | "vehicle_health_card"
  | "warning_light_card"
  | "booking_history_card"
  | "service_summary_card";

export interface AgentCard {
  type: CardType;
  [key: string]: unknown;
}

export interface SymptomCard extends AgentCard {
  type: "symptom_card";
  title: string;
  causes: Array<{
    label: string;
    urgency: "high" | "medium" | "low";
    urgency_color?: string;
    action?: string;
  }>;
}

export interface VehicleHealthCard extends AgentCard {
  type: "vehicle_health_card";
  vehicle: string;
  intervals: Array<{
    service: string;
    due_km: number | null;
    current_km: number | null;
    last_done: string | null;
    status: "overdue" | "due_soon" | "ok" | "unknown";
  }>;
}

export interface WarningLightCard extends AgentCard {
  type: "warning_light_card";
  light_name: string;
  icon?: string;
  color?: string;
  urgency: "high" | "medium" | "low";
  what_it_means: string;
  immediate_action?: string;
  can_drive?: boolean;
  drive_note?: string;
}

export interface BookingHistoryCard extends AgentCard {
  type: "booking_history_card";
  vehicle: string;
  history: Array<{
    service: string;
    date: string;
    provider?: string;
    cost?: string;
    status?: string;
  }>;
}

export interface ServiceSummaryCard extends AgentCard {
  type: "service_summary_card";
  service_name: string;
  what_it_involves: string;
  why_it_matters: string;
  typical_cost?: string;
  frequency?: string;
}

export interface AgentResponse {
  session_id: string;
  reply: string;
  card: AgentCard | null;
  quick_replies: string[] | null;
  is_streaming: boolean;
}

export interface AgentSession {
  session_id: string;
  vehicle_context: string | null;
  messages: AgentMessage[];
  started_at: string | null;
  status: string;
}

export interface AgentSessionListItem {
  session_id: string;
  vehicle_context: string | null;
  status: string;
  started_at: string | null;
  last_active_at: string | null;
  message_count: number;
}

// ---------------------------------------------------------------------------
// API Functions
// ---------------------------------------------------------------------------

/** Send a message to the agent */
export async function sendMessage(
  message: string,
  sessionId?: string | null,
  vehicleId?: number | null,
): Promise<AgentResponse> {
  const { data } = await api.post<AgentResponse>("/agent/message", {
    message,
    session_id: sessionId || undefined,
    vehicle_id: vehicleId || undefined,
  });
  return data;
}

/** List customer's chat sessions */
export async function listSessions(
  status?: string,
  limit?: number,
): Promise<AgentSessionListItem[]> {
  const params: Record<string, unknown> = {};
  if (status) params.status = status;
  if (limit) params.limit = limit;
  const { data } = await api.get<AgentSessionListItem[]>("/agent/sessions", {
    params,
  });
  return data;
}

/** Get session details with message history */
export async function getSession(
  sessionId: string,
): Promise<AgentSession> {
  const { data } = await api.get<AgentSession>(`/agent/session/${sessionId}`);
  return data;
}

/** End an active session */
export async function endSession(
  sessionId: string,
): Promise<{ success: boolean; message: string }> {
  const { data } = await api.post<{ success: boolean; message: string }>(
    `/agent/session/${sessionId}/end`,
  );
  return data;
}
