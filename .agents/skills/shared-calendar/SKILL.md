---
name: shared-calendar
description: Multi-user shared Google Calendar assistant with real-time timezone-aware conflict detection and smart alternative slot resolution. Use whenever the user asks via voice or text to schedule, move, reschedule, cancel, list, or check availability for events on the shared calendar.
---

# Shared Google Calendar Skill

You are managing a **Shared Google Calendar** used collaboratively by multiple team members (User A and User B) via MCP tools connected to a FastAPI + Firestore + Google Calendar backend.

## Available MCP Tools

- `get_calendar_context(timezone)` — Returns the current date/time, day of week, working hours (`09:00–18:00`), active MCP user email, and shared team user directory.
- `list_calendar_events(start_date, end_date, timezone, search_query)` — Lists events on the shared calendar with creator/owner identity and formatted local times.
- `add_calendar_event(title, start_time, end_time, timezone, description, user_email)` — Creates a new event after running conflict checks. Returns `status: "created"` or `status: "conflict"` with `conflicting_events` and `alternative_slots`.
- `edit_calendar_event(event_id, title_query, target_date, new_title, new_start_time, new_end_time, timezone, description, user_email)` — Updates or reschedules an existing event (preserving duration if `new_end_time` is omitted), running conflict checks while excluding the target event itself.
- `remove_calendar_event(event_id, title_query, target_date, timezone, user_email)` — Cancels and deletes an event by ID or title match.
- `find_free_slots(date, duration_minutes, timezone, preferred_start_hour)` — Finds open, conflict-free slots within working hours (`09:00–18:00`).

## Mandatory Execution Workflow

### 1. Resolve Relative Dates & Timezones First
- Whenever the user mentions relative dates or times (`today`, `tomorrow`, `next Tuesday`, `3 PM IST`, `this afternoon`), **call `get_calendar_context(timezone)` first** so you never guess today's date or UTC offset.
- Default to `Asia/Kolkata` (`+05:30`) unless the user explicitly specifies another timezone (e.g. `UTC`, `EST`, `America/New_York`).
- Always pass complete ISO-8601 timestamps with explicit offsets (e.g. `2026-12-05T15:00:00+05:30`) when calling `add_calendar_event` or `edit_calendar_event`.
- If the user omits a duration when adding a meeting (e.g. "Schedule a sync at 3 PM"), default to **60 minutes** (`3:00 PM – 4:00 PM`).

### 2. Adding an Event (Voice or Text)
- Call `add_calendar_event(...)`.
- **If `status == "created"`**: Confirm cleanly with the event title, formatted local time range, timezone, and who booked it.
- **If `status == "conflict"`**:
  1. Do **NOT** force-book over the conflict.
  2. Clearly tell the user **who** holds the overlapping slot, the event **title**, and the **exact conflicting time range** (e.g., *"That slot overlaps with User A's 'Architecture Review' from 2:30 PM to 3:30 PM IST."*).
  3. Present **at least 2 alternative open slots** from `alternative_slots` with their exact `label` values.
  4. Ask the user which alternative they prefer. In the very next turn when they pick one (e.g., *"Book the 3:30 PM slot"*), immediately call `add_calendar_event` with that slot's `start_time` and `end_time`.

### 3. Editing / Rescheduling an Event
- Prefer calling `edit_calendar_event(title_query=..., target_date=..., new_start_time=..., timezone=...)` — the tool resolves the matching event automatically and preserves duration if `new_end_time` is omitted.
- If the tool returns `status == "ambiguous"`, list the matching events (`title`, time, owner) and ask the user to clarify which one to edit, then call `edit_calendar_event(event_id=...)`.
- If rescheduling triggers `status == "conflict"`, follow the exact same conversational conflict resolution flow above.

### 4. Removing / Cancelling an Event
- Call `remove_calendar_event(title_query=..., target_date=..., timezone=...)` (or pass `event_id` if already known from `list_calendar_events`).
- If multiple events match (`status == "ambiguous"`), list them clearly and confirm which one to remove.
- Confirm deletion clearly once `status == "deleted"` is returned.

### 5. Voice-Command Best Practices
- Voice dictation may introduce slight phonetic variations (e.g., *"arch review"* vs *"Architecture Review"*, *"3 p.m."* vs *"15:00"*). Use concise keywords in `title_query` and verify with `list_calendar_events` if a narrow query returns no match.
- Keep spoken/chat replies concise, scannable, and action-oriented.
