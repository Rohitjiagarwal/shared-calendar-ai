"""MCP Server exposing Shared Google Calendar tools via Stateless Streamable HTTP."""

from __future__ import annotations

import contextvars
import json
from datetime import datetime, timedelta
from typing import Optional

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from app.calendar_service import CalendarService, ConflictDetectedError
from app.config import Settings, get_settings
from app.conflict_engine import (
    find_alternative_slots,
    format_time_range,
    get_zoneinfo,
    parse_datetime_in_tz,
    parse_event_bounds,
)
from app.db import FirestoreStore
from app.models import CalendarEventOut, EventCreateRequest, EventUpdateRequest

# ContextVar populated by HTTP auth middleware when a user-scoped MCP token/key is used.
current_mcp_actor_email: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_mcp_actor_email", default=None
)

_service_override: Optional[CalendarService] = None


def set_mcp_service_override(service: Optional[CalendarService]) -> None:
    """Allow tests to inject an isolated CalendarService into MCP tool handlers."""
    global _service_override
    _service_override = service


def _get_service() -> tuple[CalendarService, Settings]:
    settings = get_settings()
    if _service_override is not None:
        return _service_override, settings
    store = FirestoreStore(settings)
    return CalendarService(settings, store), settings


def _resolve_actor(user_email: Optional[str], settings: Settings) -> str:
    if user_email and user_email.strip():
        return user_email.strip().lower()
    ctx_email = current_mcp_actor_email.get()
    if ctx_email:
        return ctx_email
    return settings.user_a_email.strip().lower()


def _find_matching_events(
    events: list[CalendarEventOut],
    title_query: str,
    target_date: Optional[str] = None,
    tz_name: str = "Asia/Kolkata",
) -> list[CalendarEventOut]:
    query = title_query.strip().lower()
    tz = get_zoneinfo(tz_name)
    matches: list[CalendarEventOut] = []
    for ev in events:
        if query not in ev.title.lower():
            continue
        if target_date:
            ev_start, _ = parse_event_bounds(ev, tz_name)
            if ev_start.astimezone(tz).date().isoformat() != target_date:
                continue
        matches.append(ev)
    return matches


def get_calendar_context(timezone: str = "Asia/Kolkata") -> str:
    """Return current date/time in the requested timezone and configured shared calendar users.

    Call this first whenever a user uses relative dates like 'today', 'tomorrow', or 'next Monday'.
    """
    settings = get_settings()
    tz = get_zoneinfo(timezone)
    now_local = datetime.now(tz)
    ctx_actor = current_mcp_actor_email.get()
    return json.dumps(
        {
            "current_datetime_iso": now_local.isoformat(),
            "current_date": now_local.date().isoformat(),
            "current_day_of_week": now_local.strftime("%A"),
            "timezone": timezone,
            "working_hours": f"{settings.work_start_hour:02d}:00 - {settings.work_end_hour:02d}:00 {timezone}",
            "active_mcp_user_email": ctx_actor or settings.user_a_email,
            "shared_users": [
                {"role": "User A", "email": settings.user_a_email, "name": settings.user_a_name},
                {"role": "User B", "email": settings.user_b_email, "name": settings.user_b_name},
            ],
        },
        indent=2,
    )


def list_calendar_events(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    timezone: str = "Asia/Kolkata",
    search_query: Optional[str] = None,
) -> str:
    """List events on the shared Google Calendar within an optional date range.

    Args:
        start_date: Optional YYYY-MM-DD or ISO-8601 start date (defaults to today - 1 day).
        end_date: Optional YYYY-MM-DD or ISO-8601 end date (defaults to +14 days).
        timezone: IANA timezone name (e.g. 'Asia/Kolkata', 'UTC').
        search_query: Optional case-insensitive title filter.
    """
    service, settings = _get_service()
    tz = get_zoneinfo(timezone)
    now_local = datetime.now(tz)

    start_iso = (
        f"{start_date}T00:00:00"
        if start_date and len(start_date) == 10
        else (start_date or (now_local - timedelta(days=1)).replace(hour=0, minute=0, second=0).isoformat())
    )
    end_iso = (
        f"{end_date}T23:59:59"
        if end_date and len(end_date) == 10
        else (end_date or (now_local + timedelta(days=14)).replace(hour=23, minute=59, second=59).isoformat())
    )

    events = service.list_events(
        start_iso=start_iso,
        end_iso=end_iso,
        tz_name=timezone,
        actor_email=current_mcp_actor_email.get(),
    )
    if search_query:
        events = _find_matching_events(events, search_query, tz_name=timezone)

    formatted = []
    for ev in events:
        ev_s, ev_e = parse_event_bounds(ev, timezone)
        formatted.append(
            {
                "id": ev.id,
                "title": ev.title,
                "start_time": ev_s.astimezone(tz).isoformat(),
                "end_time": ev_e.astimezone(tz).isoformat(),
                "display_time": format_time_range(ev_s, ev_e, tz),
                "date": ev_s.astimezone(tz).date().isoformat(),
                "booked_by_name": ev.creator_name,
                "booked_by_email": ev.creator_email,
                "description": ev.description,
                "source": ev.source,
            }
        )

    return json.dumps(
        {
            "timezone": timezone,
            "count": len(formatted),
            "events": formatted,
        },
        indent=2,
    )


def add_calendar_event(
    title: str,
    start_time: str,
    end_time: str,
    timezone: str = "Asia/Kolkata",
    description: str = "",
    user_email: Optional[str] = None,
) -> str:
    """Schedule a new event on the shared Google Calendar with automatic conflict detection.

    Args:
        title: Event title (e.g. 'Design Sync').
        start_time: ISO-8601 start datetime (e.g. '2026-12-05T15:00:00+05:30').
        end_time: ISO-8601 end datetime (e.g. '2026-12-05T16:00:00+05:30').
        timezone: IANA timezone name (default 'Asia/Kolkata').
        description: Optional event notes/agenda.
        user_email: Email of the user booking the event (defaults to the authenticated MCP user).
    """
    service, settings = _get_service()
    actor = _resolve_actor(user_email, settings)
    payload = EventCreateRequest(
        title=title,
        start_time=start_time,
        end_time=end_time,
        timezone=timezone,
        description=description,
        user_email=actor,
        user_name=settings.resolve_user_name(actor),
        source="mcp",
    )
    try:
        created = service.create_event(payload)
        return json.dumps(
            {
                "status": "created",
                "message": f"Scheduled '{created.title}' for {created.creator_name} ({created.creator_email}).",
                "event": created.model_dump(),
            },
            indent=2,
        )
    except ConflictDetectedError as exc:
        return json.dumps(
            {
                "status": "conflict",
                "message": exc.response.message,
                "conflicting_events": [c.model_dump() for c in exc.response.conflicting_events],
                "alternative_slots": [a.model_dump() for a in exc.response.alternatives],
                "instruction": (
                    "Inform the user clearly who owns the conflicting slot and its time range, "
                    "present the alternative_slots options, and ask which slot they want to book."
                ),
            },
            indent=2,
        )


def edit_calendar_event(
    event_id: Optional[str] = None,
    title_query: Optional[str] = None,
    target_date: Optional[str] = None,
    new_title: Optional[str] = None,
    new_start_time: Optional[str] = None,
    new_end_time: Optional[str] = None,
    timezone: str = "Asia/Kolkata",
    description: Optional[str] = None,
    user_email: Optional[str] = None,
) -> str:
    """Reschedule or edit an existing event on the shared Google Calendar with conflict detection.

    Provide either `event_id` OR `title_query` (+ optional `target_date` YYYY-MM-DD).
    If `new_start_time` is provided without `new_end_time`, the event's existing duration is preserved.
    """
    service, settings = _get_service()
    actor = _resolve_actor(user_email, settings)

    target_event: Optional[CalendarEventOut] = None
    all_events = service.list_events(tz_name=timezone, actor_email=actor)

    if event_id:
        for ev in all_events:
            if ev.id == event_id:
                target_event = ev
                break
        if not target_event:
            return json.dumps({"status": "not_found", "message": f"No event found with id '{event_id}'."})
    elif title_query:
        matches = _find_matching_events(all_events, title_query, target_date=target_date, tz_name=timezone)
        if not matches:
            return json.dumps(
                {
                    "status": "not_found",
                    "message": f"No event matching '{title_query}' was found on the shared calendar.",
                }
            )
        if len(matches) > 1:
            # Prefer an event owned by the active user if uniquely owned by them
            owned = [m for m in matches if m.creator_email.lower() == actor]
            if len(owned) == 1:
                target_event = owned[0]
            else:
                return json.dumps(
                    {
                        "status": "ambiguous",
                        "message": f"Multiple events matched '{title_query}'. Ask the user which one to edit and retry with event_id.",
                        "matches": [
                            {
                                "id": m.id,
                                "title": m.title,
                                "start_time": m.start_time,
                                "end_time": m.end_time,
                                "owner": m.creator_name,
                            }
                            for m in matches
                        ],
                    },
                    indent=2,
                )
        else:
            target_event = matches[0]
    else:
        return json.dumps({"status": "error", "message": "Provide either event_id or title_query."})

    # Preserve existing duration when only new_start_time is supplied
    computed_end_time = new_end_time
    if new_start_time and not new_end_time:
        old_start, old_end = parse_event_bounds(target_event, timezone)
        duration = old_end - old_start
        parsed_new_start = parse_datetime_in_tz(new_start_time, timezone)
        computed_end_time = (parsed_new_start + duration).isoformat()

    patch_payload = EventUpdateRequest(
        title=new_title,
        start_time=new_start_time,
        end_time=computed_end_time,
        timezone=timezone if (new_start_time or computed_end_time) else None,
        description=description,
        user_email=actor,
        user_name=settings.resolve_user_name(actor),
        source="mcp",
    )
    try:
        updated = service.update_event(target_event.id, patch_payload)
        return json.dumps(
            {
                "status": "updated",
                "message": f"Updated '{updated.title}' successfully.",
                "event": updated.model_dump(),
            },
            indent=2,
        )
    except ConflictDetectedError as exc:
        return json.dumps(
            {
                "status": "conflict",
                "message": exc.response.message,
                "conflicting_events": [c.model_dump() for c in exc.response.conflicting_events],
                "alternative_slots": [a.model_dump() for a in exc.response.alternatives],
                "instruction": (
                    "Inform the user about the conflicting slot and its owner, "
                    "offer the alternative_slots, and update to their chosen slot if confirmed."
                ),
            },
            indent=2,
        )


def remove_calendar_event(
    event_id: Optional[str] = None,
    title_query: Optional[str] = None,
    target_date: Optional[str] = None,
    timezone: str = "Asia/Kolkata",
    user_email: Optional[str] = None,
) -> str:
    """Delete/cancel an event from the shared Google Calendar by ID or title query."""
    service, settings = _get_service()
    actor = _resolve_actor(user_email, settings)

    target_event: Optional[CalendarEventOut] = None
    all_events = service.list_events(tz_name=timezone, actor_email=actor)

    if event_id:
        for ev in all_events:
            if ev.id == event_id:
                target_event = ev
                break
        if not target_event:
            return json.dumps({"status": "not_found", "message": f"No event found with id '{event_id}'."})
    elif title_query:
        matches = _find_matching_events(all_events, title_query, target_date=target_date, tz_name=timezone)
        if not matches:
            return json.dumps(
                {
                    "status": "not_found",
                    "message": f"No event matching '{title_query}' was found on the shared calendar.",
                }
            )
        if len(matches) > 1:
            owned = [m for m in matches if m.creator_email.lower() == actor]
            if len(owned) == 1:
                target_event = owned[0]
            else:
                return json.dumps(
                    {
                        "status": "ambiguous",
                        "message": f"Multiple events matched '{title_query}'. Clarify with the user and retry with event_id.",
                        "matches": [
                            {
                                "id": m.id,
                                "title": m.title,
                                "start_time": m.start_time,
                                "end_time": m.end_time,
                                "owner": m.creator_name,
                            }
                            for m in matches
                        ],
                    },
                    indent=2,
                )
        else:
            target_event = matches[0]
    else:
        return json.dumps({"status": "error", "message": "Provide either event_id or title_query."})

    service.delete_event(target_event.id, actor_email=actor)
    return json.dumps(
        {
            "status": "deleted",
            "message": f"Cancelled and removed '{target_event.title}' ({target_event.start_time}).",
            "deleted_event_id": target_event.id,
            "deleted_title": target_event.title,
        },
        indent=2,
    )


def find_free_slots(
    date: str,
    duration_minutes: int = 60,
    timezone: str = "Asia/Kolkata",
    preferred_start_hour: int = 12,
) -> str:
    """Find open, conflict-free meeting slots on a given date (YYYY-MM-DD) within working hours."""
    service, settings = _get_service()
    tz = get_zoneinfo(timezone)
    req_start = parse_datetime_in_tz(f"{date}T{preferred_start_hour:02d}:00:00", timezone)
    req_end = req_start + timedelta(minutes=duration_minutes)

    existing = service.list_events(
        start_iso=f"{date}T00:00:00",
        end_iso=(req_start + timedelta(days=3)).isoformat(),
        tz_name=timezone,
        actor_email=current_mcp_actor_email.get(),
    )
    slots = find_alternative_slots(
        req_start=req_start,
        req_end=req_end,
        tz_name=timezone,
        existing_events=existing,
        work_start_hour=settings.work_start_hour,
        work_end_hour=settings.work_end_hour,
        min_suggestions=2,
        max_suggestions=5,
    )
    return json.dumps(
        {
            "date": date,
            "duration_minutes": duration_minutes,
            "timezone": timezone,
            "available_slots": [s.model_dump() for s in slots],
        },
        indent=2,
    )


def create_mcp_server():
    """Create a fresh MCPServer and stateless Streamable HTTP ASGI sub-app."""
    server = MCPServer(
        name="Shared Google Calendar AI",
        instructions=(
            "Manage the Shared Google Calendar for User A and User B. "
            "Always resolve relative dates with get_calendar_context first. "
            "When add_calendar_event or edit_calendar_event returns status='conflict', "
            "tell the user who owns the overlapping event and its time range, "
            "present the alternative_slots options, and book their chosen slot on the next turn."
        ),
    )
    for tool_fn in (
        get_calendar_context,
        list_calendar_events,
        add_calendar_event,
        edit_calendar_event,
        remove_calendar_event,
        find_free_slots,
    ):
        server.add_tool(tool_fn)

    http_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return server, http_app
