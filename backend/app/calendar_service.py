"""Google Calendar API service integrated with conflict detection and Firestore sync."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.auth import get_credentials_for_actor
from app.config import Settings
from app.conflict_engine import (
    detect_conflicts,
    find_alternative_slots,
    format_time_range,
    get_zoneinfo,
    parse_datetime_in_tz,
    validate_time_range,
)
from app.db import FirestoreStore
from app.models import (
    AlternativeSlotOut,
    CalendarEventOut,
    ConflictCheckRequest,
    ConflictCheckResponse,
    ConflictingSlotInfo,
    ConflictResponse,
    EventCreateRequest,
    EventUpdateRequest,
)

logger = logging.getLogger(__name__)


class ConflictDetectedError(Exception):
    """Raised when creating or updating an event overlaps with an existing booking."""

    def __init__(self, response: ConflictResponse) -> None:
        self.response = response
        super().__init__(response.message)


class CalendarService:
    """Coordinates Google Calendar API operations, conflict detection, and Firestore metadata."""

    def __init__(self, settings: Settings, store: FirestoreStore) -> None:
        self._settings = settings
        self._store = store

    def _build_gcal_client(self, actor_email: Optional[str], allow_fallback: bool = True):
        creds, resolved_email = get_credentials_for_actor(
            actor_email=actor_email,
            settings=self._settings,
            store=self._store,
            allow_fallback=allow_fallback,
        )
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        return service, resolved_email

    def _to_calendar_event_out(
        self,
        raw: dict[str, Any],
        metadata_map: dict[str, dict[str, Any]],
        fallback_tz: str,
    ) -> CalendarEventOut:
        event_id = raw["id"]
        meta = metadata_map.get(event_id, {})
        ext_shared = raw.get("extendedProperties", {}).get("shared", {})

        start_obj = raw.get("start", {})
        end_obj = raw.get("end", {})
        is_all_day = "dateTime" not in start_obj and "date" in start_obj

        start_time = start_obj.get("dateTime") or start_obj.get("date") or ""
        end_time = end_obj.get("dateTime") or end_obj.get("date") or ""
        event_tz = (
            start_obj.get("timeZone")
            or meta.get("timezone")
            or ext_shared.get("timezone")
            or fallback_tz
        )

        gcal_creator_email = (raw.get("creator") or {}).get("email", "")
        creator_email = (
            meta.get("creator_email")
            or ext_shared.get("creatorEmail")
            or gcal_creator_email
            or self._settings.user_a_email
        ).strip().lower()
        creator_name = (
            meta.get("creator_name")
            or ext_shared.get("creatorName")
            or self._settings.resolve_user_name(creator_email, (raw.get("creator") or {}).get("displayName"))
        )

        source = meta.get("source") or ext_shared.get("source") or "google_calendar"

        return CalendarEventOut(
            id=event_id,
            title=raw.get("summary") or "(Untitled Event)",
            description=raw.get("description") or "",
            start_time=start_time,
            end_time=end_time,
            timezone=event_tz,
            is_all_day=is_all_day,
            creator_email=creator_email,
            creator_name=creator_name,
            updated_by_email=meta.get("updated_by_email"),
            updated_by_name=meta.get("updated_by_name"),
            source=source,
            html_link=raw.get("htmlLink"),
            created_at=meta.get("created_at") or raw.get("created"),
            updated_at=meta.get("updated_at") or raw.get("updated"),
        )

    def _fetch_raw_events(
        self,
        time_min: datetime,
        time_max: datetime,
        actor_email: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        client, _ = self._build_gcal_client(actor_email, allow_fallback=True)
        try:
            items: list[dict[str, Any]] = []
            page_token: Optional[str] = None
            while True:
                resp = (
                    client.events()
                    .list(
                        calendarId=self._settings.google_calendar_id,
                        timeMin=time_min.astimezone(timezone.utc).isoformat(),
                        timeMax=time_max.astimezone(timezone.utc).isoformat(),
                        singleEvents=True,
                        orderBy="startTime",
                        maxResults=250,
                        pageToken=page_token,
                    )
                    .execute()
                )
                for ev in resp.get("items", []):
                    if ev.get("status") != "cancelled":
                        items.append(ev)
                page_token = resp.get("nextPageToken")
                if not page_token:
                    break
            return items
        except HttpError as exc:
            logger.error("Google Calendar API list error: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Google Calendar API error: {exc.reason if hasattr(exc, 'reason') else str(exc)}",
            ) from exc

    def list_events(
        self,
        start_iso: Optional[str] = None,
        end_iso: Optional[str] = None,
        tz_name: Optional[str] = None,
        actor_email: Optional[str] = None,
    ) -> list[CalendarEventOut]:
        tz = tz_name or self._settings.default_timezone
        zone = get_zoneinfo(tz)
        now_local = datetime.now(zone)

        if start_iso:
            time_min = parse_datetime_in_tz(start_iso, tz)
        else:
            time_min = (now_local - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)

        if end_iso:
            time_max = parse_datetime_in_tz(end_iso, tz)
        else:
            time_max = (now_local + timedelta(days=30)).replace(hour=23, minute=59, second=59, microsecond=0)

        raw_items = self._fetch_raw_events(time_min, time_max, actor_email=actor_email)
        metadata_map = self._store.get_all_event_metadata()

        events: list[CalendarEventOut] = []
        for raw in raw_items:
            ev = self._to_calendar_event_out(raw, metadata_map, tz)
            # Keep Firestore synchronized with external calendar.google.com changes
            if ev.id not in metadata_map:
                self._store.upsert_event_metadata(
                    ev.id,
                    {
                        "title": ev.title,
                        "description": ev.description,
                        "start_time": ev.start_time,
                        "end_time": ev.end_time,
                        "timezone": ev.timezone,
                        "is_all_day": ev.is_all_day,
                        "creator_email": ev.creator_email,
                        "creator_name": ev.creator_name,
                        "source": ev.source,
                        "html_link": ev.html_link,
                        "created_at": ev.created_at,
                        "updated_at": ev.updated_at,
                    },
                )
            events.append(ev)
        return events

    def _load_window_events_for_conflict(
        self,
        req_start: datetime,
        req_end: datetime,
        tz_name: str,
        actor_email: Optional[str],
    ) -> list[CalendarEventOut]:
        window_start = req_start - timedelta(days=1)
        window_end = req_end + timedelta(days=4)
        return self.list_events(
            start_iso=window_start.isoformat(),
            end_iso=window_end.isoformat(),
            tz_name=tz_name,
            actor_email=actor_email,
        )

    def _build_conflict_response(
        self,
        req_start: datetime,
        req_end: datetime,
        tz_name: str,
        conflicts: list[ConflictingSlotInfo],
        existing_events: list[CalendarEventOut],
        exclude_event_id: Optional[str],
        actor_email: str,
        actor_name: str,
        title: str,
        source: str,
        log_to_db: bool = True,
    ) -> ConflictResponse:
        zone = get_zoneinfo(tz_name)
        alternatives: list[AlternativeSlotOut] = find_alternative_slots(
            req_start=req_start,
            req_end=req_end,
            tz_name=tz_name,
            existing_events=existing_events,
            exclude_event_id=exclude_event_id,
            work_start_hour=self._settings.work_start_hour,
            work_end_hour=self._settings.work_end_hour,
        )
        primary = conflicts[0]
        req_range = format_time_range(req_start, req_end, zone)
        message = (
            f"Time slot {req_range} overlaps with '{primary.title}' booked by "
            f"{primary.owner_name} ({primary.owner_email}) from {primary.display_range}."
        )
        response = ConflictResponse(
            message=message,
            requested_start=req_start.astimezone(zone).isoformat(),
            requested_end=req_end.astimezone(zone).isoformat(),
            timezone=tz_name,
            conflicting_events=conflicts,
            alternatives=alternatives,
        )
        if log_to_db:
            self._store.log_conflict(
                {
                    "attempted_by_email": actor_email,
                    "attempted_by_name": actor_name,
                    "attempted_title": title,
                    "requested_start": response.requested_start,
                    "requested_end": response.requested_end,
                    "timezone": tz_name,
                    "conflicting_with_email": primary.owner_email,
                    "conflicting_with_title": primary.title,
                    "source": source,
                    "suggested_alternatives": [alt.model_dump() for alt in alternatives],
                }
            )
        return response

    def check_conflict(self, payload: ConflictCheckRequest, actor_email: Optional[str] = None) -> ConflictCheckResponse:
        try:
            req_start, req_end, zone = validate_time_range(
                payload.start_time, payload.end_time, payload.timezone
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        existing = self._load_window_events_for_conflict(req_start, req_end, payload.timezone, actor_email)
        conflicts = detect_conflicts(
            req_start, req_end, payload.timezone, existing, exclude_event_id=payload.exclude_event_id
        )
        if not conflicts:
            return ConflictCheckResponse(has_conflict=False, message="Time slot is available.")

        alternatives = find_alternative_slots(
            req_start=req_start,
            req_end=req_end,
            tz_name=payload.timezone,
            existing_events=existing,
            exclude_event_id=payload.exclude_event_id,
            work_start_hour=self._settings.work_start_hour,
            work_end_hour=self._settings.work_end_hour,
        )
        primary = conflicts[0]
        return ConflictCheckResponse(
            has_conflict=True,
            message=(
                f"Overlaps with '{primary.title}' booked by {primary.owner_name} "
                f"({primary.display_range})."
            ),
            conflicting_events=conflicts,
            alternatives=alternatives,
        )

    def create_event(self, payload: EventCreateRequest) -> CalendarEventOut:
        try:
            req_start, req_end, zone = validate_time_range(
                payload.start_time, payload.end_time, payload.timezone
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        actor_email = payload.user_email.strip().lower()
        actor_name = self._settings.resolve_user_name(actor_email, payload.user_name)

        existing = self._load_window_events_for_conflict(req_start, req_end, payload.timezone, actor_email)
        conflicts = detect_conflicts(req_start, req_end, payload.timezone, existing)
        if conflicts:
            conflict_resp = self._build_conflict_response(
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
            raise ConflictDetectedError(conflict_resp)

        client, _ = self._build_gcal_client(actor_email, allow_fallback=True)
        body = {
            "summary": payload.title.strip(),
            "description": payload.description.strip(),
            "start": {
                "dateTime": req_start.astimezone(zone).isoformat(),
                "timeZone": payload.timezone,
            },
            "end": {
                "dateTime": req_end.astimezone(zone).isoformat(),
                "timeZone": payload.timezone,
            },
            "extendedProperties": {
                "shared": {
                    "creatorEmail": actor_email,
                    "creatorName": actor_name,
                    "source": payload.source,
                    "timezone": payload.timezone,
                }
            },
        }
        try:
            created = (
                client.events()
                .insert(calendarId=self._settings.google_calendar_id, body=body)
                .execute()
            )
        except HttpError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to insert Google Calendar event: {exc}",
            ) from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        meta = {
            "title": payload.title.strip(),
            "description": payload.description.strip(),
            "start_time": req_start.astimezone(zone).isoformat(),
            "end_time": req_end.astimezone(zone).isoformat(),
            "timezone": payload.timezone,
            "is_all_day": False,
            "creator_email": actor_email,
            "creator_name": actor_name,
            "updated_by_email": actor_email,
            "updated_by_name": actor_name,
            "source": payload.source,
            "html_link": created.get("htmlLink"),
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        self._store.upsert_event_metadata(created["id"], meta)
        return self._to_calendar_event_out(created, {created["id"]: meta}, payload.timezone)

    def update_event(self, event_id: str, payload: EventUpdateRequest) -> CalendarEventOut:
        actor_email = payload.user_email.strip().lower()
        actor_name = self._settings.resolve_user_name(actor_email, payload.user_name)
        client, _ = self._build_gcal_client(actor_email, allow_fallback=True)

        try:
            existing_raw = (
                client.events()
                .get(calendarId=self._settings.google_calendar_id, eventId=event_id)
                .execute()
            )
            if existing_raw.get("status") == "cancelled":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
        except HttpError as exc:
            if getattr(exc, "resp", None) and exc.resp.status in (404, 410):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.") from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        existing_meta = self._store.get_event_metadata(event_id) or {}
        existing_out = self._to_calendar_event_out(
            existing_raw,
            {event_id: existing_meta},
            self._settings.default_timezone,
        )

        target_tz = payload.timezone or existing_out.timezone or self._settings.default_timezone
        target_start_str = payload.start_time or existing_out.start_time
        target_end_str = payload.end_time or existing_out.end_time
        target_title = payload.title.strip() if payload.title is not None else existing_out.title
        target_desc = payload.description.strip() if payload.description is not None else existing_out.description

        try:
            req_start, req_end, zone = validate_time_range(target_start_str, target_end_str, target_tz)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        # Run conflict check excluding the event being edited
        window_events = self._load_window_events_for_conflict(req_start, req_end, target_tz, actor_email)
        conflicts = detect_conflicts(
            req_start, req_end, target_tz, window_events, exclude_event_id=event_id
        )
        if conflicts:
            conflict_resp = self._build_conflict_response(
                req_start=req_start,
                req_end=req_end,
                tz_name=target_tz,
                conflicts=conflicts,
                existing_events=window_events,
                exclude_event_id=event_id,
                actor_email=actor_email,
                actor_name=actor_name,
                title=target_title,
                source=payload.source,
                log_to_db=True,
            )
            raise ConflictDetectedError(conflict_resp)

        ext_shared = dict((existing_raw.get("extendedProperties") or {}).get("shared") or {})
        ext_shared.setdefault("creatorEmail", existing_out.creator_email)
        ext_shared.setdefault("creatorName", existing_out.creator_name)
        ext_shared["updatedByEmail"] = actor_email
        ext_shared["updatedByName"] = actor_name
        ext_shared["source"] = payload.source
        ext_shared["timezone"] = target_tz

        patch_body = {
            "summary": target_title,
            "description": target_desc,
            "start": {
                "dateTime": req_start.astimezone(zone).isoformat(),
                "timeZone": target_tz,
            },
            "end": {
                "dateTime": req_end.astimezone(zone).isoformat(),
                "timeZone": target_tz,
            },
            "extendedProperties": {"shared": ext_shared},
        }
        try:
            updated = (
                client.events()
                .patch(
                    calendarId=self._settings.google_calendar_id,
                    eventId=event_id,
                    body=patch_body,
                )
                .execute()
            )
        except HttpError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to update Google Calendar event: {exc}",
            ) from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        meta = {
            **existing_meta,
            "title": target_title,
            "description": target_desc,
            "start_time": req_start.astimezone(zone).isoformat(),
            "end_time": req_end.astimezone(zone).isoformat(),
            "timezone": target_tz,
            "is_all_day": False,
            "creator_email": existing_out.creator_email,
            "creator_name": existing_out.creator_name,
            "updated_by_email": actor_email,
            "updated_by_name": actor_name,
            "source": payload.source,
            "html_link": updated.get("htmlLink"),
            "updated_at": now_iso,
        }
        self._store.upsert_event_metadata(event_id, meta)
        return self._to_calendar_event_out(updated, {event_id: meta}, target_tz)

    def delete_event(self, event_id: str, actor_email: str) -> dict[str, str]:
        normalized_actor = actor_email.strip().lower()
        client, _ = self._build_gcal_client(normalized_actor, allow_fallback=True)
        try:
            client.events().delete(
                calendarId=self._settings.google_calendar_id,
                eventId=event_id,
            ).execute()
        except HttpError as exc:
            if getattr(exc, "resp", None) and exc.resp.status in (404, 410):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.") from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to delete Google Calendar event: {exc}",
            ) from exc

        self._store.mark_event_deleted(event_id, normalized_actor)
        return {"status": "deleted", "event_id": event_id, "deleted_by": normalized_actor}
