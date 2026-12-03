export interface CalendarEvent {
  id: string;
  title: string;
  description: string;
  start_time: string;
  end_time: string;
  timezone: string;
  is_all_day: boolean;
  creator_email: string;
  creator_name: string;
  updated_by_email?: string | null;
  updated_by_name?: string | null;
  source: "web" | "mcp" | "google_calendar" | string;
  html_link?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ConflictingSlot {
  event_id: string;
  title: string;
  owner_email: string;
  owner_name: string;
  start_time: string;
  end_time: string;
  display_range: string;
}

export interface AlternativeSlot {
  start_time: string;
  end_time: string;
  timezone: string;
  label: string;
  is_same_day: boolean;
}

export interface ConflictPayload {
  status?: string;
  has_conflict?: boolean;
  message: string;
  conflicting_events: ConflictingSlot[];
  alternatives: AlternativeSlot[];
}

export interface ConflictLogEntry {
  id: string;
  attempted_by_email: string;
  attempted_by_name: string;
  attempted_title: string;
  requested_start: string;
  requested_end: string;
  timezone: string;
  conflicting_with_email: string;
  conflicting_with_title: string;
  source: string;
  suggested_alternatives: AlternativeSlot[];
  created_at: string;
}

export interface AuthUserStatus {
  role: string;
  email: string;
  name: string;
  connected: boolean;
}
