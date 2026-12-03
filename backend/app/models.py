"""Pydantic models for events, conflicts, slot suggestions, and auth payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class EventCreateRequest(BaseModel):
    """Request payload for creating a shared calendar event."""

    title: str = Field(..., min_length=1, max_length=250)
    start_time: str = Field(..., description="ISO-8601 datetime string")
    end_time: str = Field(..., description="ISO-8601 datetime string")
    timezone: str = Field(default="Asia/Kolkata", description="IANA timezone name")
    description: str = Field(default="", max_length=4000)
    user_email: str = Field(..., description="Email of the user booking the event")
    user_name: Optional[str] = Field(default=None, description="Display name of the booking user")
    source: Literal["web", "mcp", "google_calendar"] = Field(default="web")


class EventUpdateRequest(BaseModel):
    """Request payload for partially updating an existing calendar event."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=250)
    start_time: Optional[str] = Field(default=None, description="ISO-8601 datetime string")
    end_time: Optional[str] = Field(default=None, description="ISO-8601 datetime string")
    timezone: Optional[str] = Field(default=None, description="IANA timezone name")
    description: Optional[str] = Field(default=None, max_length=4000)
    user_email: str = Field(..., description="Email of the user performing the edit")
    user_name: Optional[str] = Field(default=None)
    source: Literal["web", "mcp", "google_calendar"] = Field(default="web")


class ConflictCheckRequest(BaseModel):
    """Request payload for pre-checking whether a proposed interval conflicts."""

    start_time: str
    end_time: str
    timezone: str = "Asia/Kolkata"
    exclude_event_id: Optional[str] = None


class CalendarEventOut(BaseModel):
    """Unified calendar event model returned by the API."""

    id: str
    title: str
    description: str = ""
    start_time: str
    end_time: str
    timezone: str
    is_all_day: bool = False
    creator_email: str
    creator_name: str
    updated_by_email: Optional[str] = None
    updated_by_name: Optional[str] = None
    source: str = "google_calendar"
    html_link: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ConflictingSlotInfo(BaseModel):
    """Details about an existing event that conflicts with a requested booking."""

    event_id: str
    title: str
    owner_email: str
    owner_name: str
    start_time: str
    end_time: str
    display_range: str


class AlternativeSlotOut(BaseModel):
    """Suggested conflict-free time slot within working hours."""

    start_time: str
    end_time: str
    timezone: str
    label: str
    is_same_day: bool = True


class ConflictResponse(BaseModel):
    """Structured conflict response returned with HTTP 409."""

    status: Literal["conflict"] = "conflict"
    message: str
    requested_start: str
    requested_end: str
    timezone: str
    conflicting_events: list[ConflictingSlotInfo]
    alternatives: list[AlternativeSlotOut]


class ConflictCheckResponse(BaseModel):
    """Response for non-mutating conflict preview checks."""

    has_conflict: bool
    message: str
    conflicting_events: list[ConflictingSlotInfo] = Field(default_factory=list)
    alternatives: list[AlternativeSlotOut] = Field(default_factory=list)


class ConflictLogOut(BaseModel):
    """Audit record stored in Firestore when a conflict occurs."""

    id: str
    attempted_by_email: str
    attempted_by_name: str
    attempted_title: str
    requested_start: str
    requested_end: str
    timezone: str
    conflicting_with_email: str
    conflicting_with_title: str
    source: str
    suggested_alternatives: list[AlternativeSlotOut] = Field(default_factory=list)
    created_at: str


class TokenSyncRequest(BaseModel):
    """Payload sent by NextAuth callback to persist user's Google OAuth tokens."""

    email: str
    name: Optional[str] = None
    picture: Optional[str] = None
    access_token: str
    refresh_token: Optional[str] = None
    expires_at: Optional[int] = None
    scope: Optional[str] = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class EventListResponse(BaseModel):
    """Response for GET /events."""

    calendar_id: str
    timezone: str
    count: int
    synced_at: str
    events: list[CalendarEventOut]
