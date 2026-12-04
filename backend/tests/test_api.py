"""FastAPI integration tests covering CRUD, 409 conflict responses, auth, and MCP tools."""

from __future__ import annotations

from typing import Any, Optional

import pytest
from fastapi.testclient import TestClient

from app.calendar_service import CalendarService, ConflictDetectedError
from app.config import Settings
from app.main import create_app, get_calendar_service, get_store
from app.mcp_server import set_mcp_service_override
from app.models import (
    CalendarEventOut,
    ConflictCheckRequest,
    EventCreateRequest,
    EventUpdateRequest,
)


class FakeStore:
    """In-memory Firestore replacement for fast, isolated API tests."""

    enabled = True

    def __init__(self) -> None:
        self.tokens: dict[str, dict[str, Any]] = {}
        self.events_meta: dict[str, dict[str, Any]] = {}
        self.conflict_logs: list[dict[str, Any]] = []

    def save_user_token(self, token_data: dict[str, Any]) -> None:
        self.tokens[token_data["email"].lower()] = token_data

    def get_user_token(self, email: str) -> Optional[dict[str, Any]]:
        return self.tokens.get(email.lower())

    def list_user_tokens(self) -> list[dict[str, Any]]:
        return list(self.tokens.values())

    def upsert_event_metadata(self, event_id: str, data: dict[str, Any]) -> None:
        self.events_meta[event_id] = {**self.events_meta.get(event_id, {}), **data, "id": event_id}

    def get_event_metadata(self, event_id: str) -> Optional[dict[str, Any]]:
        return self.events_meta.get(event_id)

    def get_all_event_metadata(self) -> dict[str, dict[str, Any]]:
        return dict(self.events_meta)

    def mark_event_deleted(self, event_id: str, deleted_by: str) -> None:
        self.events_meta.pop(event_id, None)

    def log_conflict(self, conflict_entry: dict[str, Any]) -> str:
        entry_id = f"conflict-{len(self.conflict_logs) + 1}"
        self.conflict_logs.append({"id": entry_id, "created_at": "2026-12-10T09:00:00Z", **conflict_entry})
        return entry_id

    def list_conflict_logs(self, limit: int = 25) -> list[dict[str, Any]]:
        return list(reversed(self.conflict_logs))[:limit]


class FakeCalendarService(CalendarService):
    """CalendarService backed by an in-memory Google Calendar store instead of live HTTP calls."""

    def __init__(self, settings: Settings, store: FakeStore) -> None:
        super().__init__(settings, store)  # type: ignore[arg-type]
        self._raw_events: dict[str, dict[str, Any]] = {}
        self._counter = 0

    def _fetch_raw_events(self, time_min, time_max, actor_email=None):
        return list(self._raw_events.values())

    def create_event(self, payload: EventCreateRequest) -> CalendarEventOut:
        from app.conflict_engine import detect_conflicts, validate_time_range

        req_start, req_end, zone = validate_time_range(payload.start_time, payload.end_time, payload.timezone)
        actor_email = payload.user_email.strip().lower()
        actor_name = self._settings.resolve_user_name(actor_email, payload.user_name)

        existing = self.list_events(tz_name=payload.timezone, actor_email=actor_email)
        conflicts = detect_conflicts(req_start, req_end, payload.timezone, existing)
        if conflicts:
            raise ConflictDetectedError(
                self._build_conflict_response(
                    req_start=req_start,
                    req_end=req_end,
                    tz_name=payload.timezone,
                    conflicts=conflicts,
                    existing_events=existing,
                    exclude_event_id=None,
                    actor_email=actor_email,
                    actor_name=actor_name,
                    title=payload.title,
                    source=payload.source,
                    log_to_db=True,
                )
            )

        self._counter += 1
        ev_id = f"gcal_{self._counter}"
        raw = {
            "id": ev_id,
            "summary": payload.title,
            "description": payload.description,
            "start": {"dateTime": req_start.astimezone(zone).isoformat(), "timeZone": payload.timezone},
            "end": {"dateTime": req_end.astimezone(zone).isoformat(), "timeZone": payload.timezone},
            "creator": {"email": actor_email, "displayName": actor_name},
            "htmlLink": f"https://calendar.google.com/event?eid={ev_id}",
        }
        self._raw_events[ev_id] = raw
        meta = {
            "title": payload.title,
            "description": payload.description,
            "start_time": raw["start"]["dateTime"],
            "end_time": raw["end"]["dateTime"],
            "timezone": payload.timezone,
            "creator_email": actor_email,
            "creator_name": actor_name,
            "source": payload.source,
        }
        self._store.upsert_event_metadata(ev_id, meta)
        return self._to_calendar_event_out(raw, {ev_id: meta}, payload.timezone)

    def update_event(self, event_id: str, payload: EventUpdateRequest) -> CalendarEventOut:
        from fastapi import HTTPException
        from app.conflict_engine import detect_conflicts, validate_time_range

        if event_id not in self._raw_events:
            raise HTTPException(status_code=404, detail="Event not found.")
        raw = self._raw_events[event_id]
        existing_meta = self._store.get_event_metadata(event_id) or {}
        existing_out = self._to_calendar_event_out(raw, {event_id: existing_meta}, self._settings.default_timezone)

        target_tz = payload.timezone or existing_out.timezone
        req_start, req_end, zone = validate_time_range(
            payload.start_time or existing_out.start_time,
            payload.end_time or existing_out.end_time,
            target_tz,
        )
        actor_email = payload.user_email.strip().lower()
        actor_name = self._settings.resolve_user_name(actor_email, payload.user_name)
        target_title = payload.title or existing_out.title

        all_events = self.list_events(tz_name=target_tz, actor_email=actor_email)
        conflicts = detect_conflicts(req_start, req_end, target_tz, all_events, exclude_event_id=event_id)
        if conflicts:
            raise ConflictDetectedError(
                self._build_conflict_response(
                    req_start=req_start,
                    req_end=req_end,
                    tz_name=target_tz,
                    conflicts=conflicts,
                    existing_events=all_events,
                    exclude_event_id=event_id,
                    actor_email=actor_email,
                    actor_name=actor_name,
                    title=target_title,
                    source=payload.source,
                    log_to_db=True,
                )
            )

        raw["summary"] = target_title
        raw["start"] = {"dateTime": req_start.astimezone(zone).isoformat(), "timeZone": target_tz}
        raw["end"] = {"dateTime": req_end.astimezone(zone).isoformat(), "timeZone": target_tz}
        meta = {
            **existing_meta,
            "title": target_title,
            "start_time": raw["start"]["dateTime"],
            "end_time": raw["end"]["dateTime"],
            "timezone": target_tz,
            "updated_by_email": actor_email,
            "updated_by_name": actor_name,
        }
        self._store.upsert_event_metadata(event_id, meta)
        return self._to_calendar_event_out(raw, {event_id: meta}, target_tz)

    def delete_event(self, event_id: str, actor_email: str) -> dict[str, str]:
        from fastapi import HTTPException

        if event_id not in self._raw_events:
            raise HTTPException(status_code=404, detail="Event not found.")
        del self._raw_events[event_id]
        self._store.mark_event_deleted(event_id, actor_email)
        return {"status": "deleted", "event_id": event_id, "deleted_by": actor_email}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("BACKEND_API_KEY", "test-backend-secret")
    monkeypatch.setenv("MCP_TOKEN_USER_A", "test-mcp-user-a")
    monkeypatch.setenv("MCP_TOKEN_USER_B", "test-mcp-user-b")
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "shared-test@group.calendar.google.com")
    monkeypatch.setenv("USER_A_EMAIL", "rohitags2004@gmail.com")
    monkeypatch.setenv("USER_B_EMAIL", "rohitag177@gmail.com")

    from app.config import get_settings

    get_settings.cache_clear()
    cfg = get_settings()
    fake_store = FakeStore()
    fake_service = FakeCalendarService(cfg, fake_store)
    test_app = create_app()

    test_app.dependency_overrides[get_store] = lambda: fake_store
    test_app.dependency_overrides[get_calendar_service] = lambda: fake_service
    set_mcp_service_override(fake_service)

    with TestClient(test_app) as tc:
        yield tc, fake_store

    set_mcp_service_override(None)
    test_app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_crud_and_cross_user_conflict_flow(client):
    tc, fake_store = client
    headers = {"Authorization": "Bearer test-backend-secret"}

    # Unauthenticated POST must be rejected
    unauth = tc.post(
        "/events",
        json={
            "title": "Blocked",
            "start_time": "2026-12-10T10:00:00+05:30",
            "end_time": "2026-12-10T11:00:00+05:30",
            "user_email": "rohitags2004@gmail.com",
        },
    )
    assert unauth.status_code == 401

    # 1. User A creates 14:30 - 15:30 IST
    create_a = tc.post(
        "/events",
        headers=headers,
        json={
            "title": "Architecture Review",
            "start_time": "2026-12-10T14:30:00+05:30",
            "end_time": "2026-12-10T15:30:00+05:30",
            "timezone": "Asia/Kolkata",
            "user_email": "rohitags2004@gmail.com",
            "source": "web",
        },
    )
    assert create_a.status_code == 201
    ev_a = create_a.json()
    assert ev_a["creator_email"] == "rohitags2004@gmail.com"

    # 2. User B tries overlapping 14:00 - 15:00 IST -> 409 Conflict with >= 2 alternatives
    create_b_conflict = tc.post(
        "/events",
        headers=headers,
        json={
            "title": "Design Sync",
            "start_time": "2026-12-10T14:00:00+05:30",
            "end_time": "2026-12-10T15:00:00+05:30",
            "timezone": "Asia/Kolkata",
            "user_email": "rohitag177@gmail.com",
            "source": "mcp",
        },
    )
    assert create_b_conflict.status_code == 409
    body = create_b_conflict.json()
    assert body["status"] == "conflict"
    assert body["conflicting_events"][0]["owner_email"] == "rohitags2004@gmail.com"
    assert len(body["alternatives"]) >= 2
    assert len(fake_store.conflict_logs) == 1

    # 3. User B books the first suggested alternative slot -> 201 Created!
    chosen = body["alternatives"][0]
    create_b_ok = tc.post(
        "/events",
        headers=headers,
        json={
            "title": "Design Sync",
            "start_time": chosen["start_time"],
            "end_time": chosen["end_time"],
            "timezone": chosen["timezone"],
            "user_email": "rohitag177@gmail.com",
            "source": "mcp",
        },
    )
    assert create_b_ok.status_code == 201
    ev_b = create_b_ok.json()

    # 4. PATCH User B's event into User A's slot -> 409 Conflict; PATCH into 17:00-18:00 -> 200 OK
    patch_conflict = tc.patch(
        f"/events/{ev_b['id']}",
        headers=headers,
        json={
            "start_time": "2026-12-10T15:00:00+05:30",
            "end_time": "2026-12-10T16:00:00+05:30",
            "timezone": "Asia/Kolkata",
            "user_email": "rohitag177@gmail.com",
        },
    )
    assert patch_conflict.status_code == 409

    patch_ok = tc.patch(
        f"/events/{ev_b['id']}",
        headers=headers,
        json={
            "start_time": "2026-12-10T17:00:00+05:30",
            "end_time": "2026-12-10T18:00:00+05:30",
            "timezone": "Asia/Kolkata",
            "user_email": "rohitag177@gmail.com",
        },
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["title"] == "Design Sync"

    # 5. GET /events shows both events
    listed = tc.get("/events?tz=Asia/Kolkata").json()
    assert listed["count"] == 2

    # 6. DELETE User B's event -> 200 OK and count drops to 1
    deleted = tc.delete(
        f"/events/{ev_b['id']}?user_email=rohitag177@gmail.com",
        headers=headers,
    )
    assert deleted.status_code == 200
    assert tc.get("/events").json()["count"] == 1


def test_mcp_auth_middleware_rejects_unauthorized(client):
    tc, _ = client
    resp = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp.status_code == 401

    bad_url = tc.post("/u/wrong-token/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert bad_url.status_code == 401

    # Valid HEAD & non-SSE GET probes (used by Gemini Developer Mode URL verification) return 200
    head_ok = tc.head("/u/test-mcp-user-a/mcp")
    assert head_ok.status_code == 200
    get_ok = tc.get("/u/test-mcp-user-a/mcp", headers={"Accept": "application/json"})
    assert get_ok.status_code == 200
    assert get_ok.json()["transport"] == "streamable-http"


def test_mcp_streamable_http_tools_and_conflict_flow(client):
    tc, _ = client
    mcp_headers_a = {
        "Authorization": "Bearer test-mcp-user-a",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    # Initialize MCP session
    init_resp = tc.post(
        "/mcp",
        headers=mcp_headers_a,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
            },
        },
    )
    assert init_resp.status_code == 200
    assert "result" in init_resp.json()

    # List registered MCP tools
    list_resp = tc.post(
        "/mcp",
        headers=mcp_headers_a,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    assert list_resp.status_code == 200
    tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
    assert {
        "get_calendar_context",
        "list_calendar_events",
        "add_calendar_event",
        "edit_calendar_event",
        "remove_calendar_event",
        "find_free_slots",
    }.issubset(tool_names)

    # User A books via /mcp
    add_a = tc.post(
        "/mcp",
        headers=mcp_headers_a,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "add_calendar_event",
                "arguments": {
                    "title": "Architecture Review",
                    "start_time": "2026-12-10T14:30:00+05:30",
                    "end_time": "2026-12-10T15:30:00+05:30",
                    "timezone": "Asia/Kolkata",
                },
            },
        },
    )
    assert add_a.status_code == 200
    assert '"status": "created"' in add_a.json()["result"]["content"][0]["text"]

    # User B triggers conflict via user-scoped /u/{key}/mcp URL
    add_b_conflict = tc.post(
        "/u/test-mcp-user-b/mcp",
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "add_calendar_event",
                "arguments": {
                    "title": "Design Sync",
                    "start_time": "2026-12-10T14:00:00+05:30",
                    "end_time": "2026-12-10T15:00:00+05:30",
                    "timezone": "Asia/Kolkata",
                },
            },
        },
    )
    assert add_b_conflict.status_code == 200
    conflict_text = add_b_conflict.json()["result"]["content"][0]["text"]
    assert '"status": "conflict"' in conflict_text
    assert "rohitags2004@gmail.com" in conflict_text
    assert '"alternative_slots"' in conflict_text

    # User B books via MCP at 16:00-17:00 IST, then reschedules via title_query preserving 1h duration
    add_b_ok = tc.post(
        "/u/test-mcp-user-b/mcp",
        headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "add_calendar_event",
                "arguments": {
                    "title": "Design Sync",
                    "start_time": "2026-12-10T16:00:00+05:30",
                    "end_time": "2026-12-10T17:00:00+05:30",
                    "timezone": "Asia/Kolkata",
                },
            },
        },
    )
    assert add_b_ok.status_code == 200
    assert '"status": "created"' in add_b_ok.json()["result"]["content"][0]["text"]

    edit_b = tc.post(
        "/u/test-mcp-user-b/mcp",
        headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        json={
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "edit_calendar_event",
                "arguments": {
                    "title_query": "Design Sync",
                    "new_start_time": "2026-12-10T17:00:00+05:30",
                    "timezone": "Asia/Kolkata",
                },
            },
        },
    )
    assert edit_b.status_code == 200
    edit_text = edit_b.json()["result"]["content"][0]["text"]
    assert '"status": "updated"' in edit_text
    assert "18:00:00" in edit_text

    # User B removes Design Sync by title_query
    del_b = tc.post(
        "/u/test-mcp-user-b/mcp",
        headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        json={
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "remove_calendar_event",
                "arguments": {"title_query": "Design Sync", "timezone": "Asia/Kolkata"},
            },
        },
    )
    assert del_b.status_code == 200
    assert '"status": "deleted"' in del_b.json()["result"]["content"][0]["text"]
