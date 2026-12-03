"""Local stdio MCP bridge communicating with the deployed FastAPI backend over HTTPS.

Useful for Claude Desktop or local CLI agents that prefer stdio transport while
authenticating every request to the cloud backend with an env-configured Bearer token.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from mcp.server.mcpserver import MCPServer

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")
BACKEND_API_KEY = os.environ.get("BACKEND_API_KEY", "")
DEFAULT_USER_EMAIL = os.environ.get("MCP_USER_EMAIL", "")
DEFAULT_TIMEZONE = os.environ.get("DEFAULT_TIMEZONE", "Asia/Kolkata")

mcp = MCPServer("Shared Google Calendar (Stdio Bridge)")


def _headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if BACKEND_API_KEY:
        headers["Authorization"] = f"Bearer {BACKEND_API_KEY}"
    return headers


@mcp.tool()
def get_calendar_context(timezone: str = DEFAULT_TIMEZONE) -> str:
    """Return current date/time in the target timezone and active user email."""
    now = datetime.now(ZoneInfo(timezone))
    return json.dumps(
        {
            "current_datetime_iso": now.isoformat(),
            "current_date": now.date().isoformat(),
            "current_day_of_week": now.strftime("%A"),
            "timezone": timezone,
            "active_user_email": DEFAULT_USER_EMAIL,
        },
        indent=2,
    )


@mcp.tool()
async def list_calendar_events(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    timezone: str = DEFAULT_TIMEZONE,
    search_query: Optional[str] = None,
) -> str:
    """List events from the deployed shared calendar API."""
    params: dict[str, str] = {"tz": timezone}
    if start_date:
        params["start"] = f"{start_date}T00:00:00" if len(start_date) == 10 else start_date
    if end_date:
        params["end"] = f"{end_date}T23:59:59" if len(end_date) == 10 else end_date
    if DEFAULT_USER_EMAIL:
        params["user_email"] = DEFAULT_USER_EMAIL

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(f"{BACKEND_URL}/events", params=params, headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    events = data.get("events", [])
    if search_query:
        q = search_query.strip().lower()
        events = [e for e in events if q in e.get("title", "").lower()]
    return json.dumps({"timezone": timezone, "count": len(events), "events": events}, indent=2)


@mcp.tool()
async def add_calendar_event(
    title: str,
    start_time: str,
    end_time: str,
    timezone: str = DEFAULT_TIMEZONE,
    description: str = "",
    user_email: Optional[str] = None,
) -> str:
    """Create a new shared calendar event via the cloud backend API."""
    actor = (user_email or DEFAULT_USER_EMAIL).strip()
    payload = {
        "title": title,
        "start_time": start_time,
        "end_time": end_time,
        "timezone": timezone,
        "description": description,
        "user_email": actor,
        "source": "mcp",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(f"{BACKEND_URL}/events", json=payload, headers=_headers())
        if resp.status_code == 409:
            return json.dumps(resp.json(), indent=2)
        resp.raise_for_status()
        return json.dumps({"status": "created", "event": resp.json()}, indent=2)


@mcp.tool()
async def edit_calendar_event(
    event_id: str,
    new_title: Optional[str] = None,
    new_start_time: Optional[str] = None,
    new_end_time: Optional[str] = None,
    timezone: str = DEFAULT_TIMEZONE,
    description: Optional[str] = None,
    user_email: Optional[str] = None,
) -> str:
    """Edit or reschedule an existing shared calendar event by ID."""
    actor = (user_email or DEFAULT_USER_EMAIL).strip()
    payload: dict[str, object] = {"user_email": actor, "source": "mcp", "timezone": timezone}
    if new_title is not None:
        payload["title"] = new_title
    if new_start_time is not None:
        payload["start_time"] = new_start_time
    if new_end_time is not None:
        payload["end_time"] = new_end_time
    if description is not None:
        payload["description"] = description

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.patch(f"{BACKEND_URL}/events/{event_id}", json=payload, headers=_headers())
        if resp.status_code == 409:
            return json.dumps(resp.json(), indent=2)
        resp.raise_for_status()
        return json.dumps({"status": "updated", "event": resp.json()}, indent=2)


@mcp.tool()
async def remove_calendar_event(
    event_id: str,
    user_email: Optional[str] = None,
) -> str:
    """Remove an event from the shared calendar by ID."""
    actor = (user_email or DEFAULT_USER_EMAIL).strip()
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.delete(
            f"{BACKEND_URL}/events/{event_id}",
            params={"user_email": actor},
            headers=_headers(),
        )
        resp.raise_for_status()
        return json.dumps(resp.json(), indent=2)


@mcp.tool()
async def find_free_slots(
    date: str,
    duration_minutes: int = 60,
    timezone: str = DEFAULT_TIMEZONE,
    preferred_start_hour: int = 12,
) -> str:
    """Check conflict-free slots on a given date using the backend conflict-check endpoint."""
    tz = ZoneInfo(timezone)
    start_dt = datetime.fromisoformat(f"{date}T{preferred_start_hour:02d}:00:00").replace(tzinfo=tz)
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{BACKEND_URL}/events/check-conflict",
            json={"start_time": start_dt.isoformat(), "end_time": end_dt.isoformat(), "timezone": timezone},
            headers=_headers(),
        )
        resp.raise_for_status()
        return json.dumps(resp.json(), indent=2)


if __name__ == "__main__":
    mcp.run(transport="stdio")
