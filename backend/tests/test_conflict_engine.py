"""Unit tests for timezone-aware conflict detection and working-hours slot suggestions."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.conflict_engine import (
    detect_conflicts,
    find_alternative_slots,
    intervals_overlap,
    parse_datetime_in_tz,
    validate_time_range,
)
from app.models import CalendarEventOut

IST = ZoneInfo("Asia/Kolkata")


def _make_event(
    event_id: str,
    title: str,
    start: str,
    end: str,
    tz: str = "Asia/Kolkata",
    owner_email: str = "rohitags2004@gmail.com",
    owner_name: str = "Rohit Agarwal (User A)",
    is_all_day: bool = False,
) -> CalendarEventOut:
    return CalendarEventOut(
        id=event_id,
        title=title,
        start_time=start,
        end_time=end,
        timezone=tz,
        is_all_day=is_all_day,
        creator_email=owner_email,
        creator_name=owner_name,
    )


def test_back_to_back_boundaries_do_not_conflict():
    """Exact adjacent bookings (14:00-15:00 and 15:00-16:00) must NOT conflict."""
    existing = [
        _make_event("e1", "Design Sync", "2026-12-10T14:00:00+05:30", "2026-12-10T15:00:00+05:30")
    ]
    req_start = parse_datetime_in_tz("2026-12-10T15:00:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T16:00:00+05:30", "Asia/Kolkata")

    conflicts = detect_conflicts(req_start, req_end, "Asia/Kolkata", existing)
    assert conflicts == []

    # Also test immediately before (13:00-14:00)
    req_before_s = parse_datetime_in_tz("2026-12-10T13:00:00+05:30", "Asia/Kolkata")
    req_before_e = parse_datetime_in_tz("2026-12-10T14:00:00+05:30", "Asia/Kolkata")
    assert detect_conflicts(req_before_s, req_before_e, "Asia/Kolkata", existing) == []


def test_partial_overlap_across_users():
    """2:00-3:00 PM overlaps with User A's 2:30-3:30 PM booking."""
    existing = [
        _make_event(
            "e1",
            "Architecture Review",
            "2026-12-10T14:30:00+05:30",
            "2026-12-10T15:30:00+05:30",
            owner_email="rohitags2004@gmail.com",
            owner_name="User A",
        )
    ]
    req_start = parse_datetime_in_tz("2026-12-10T14:00:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T15:00:00+05:30", "Asia/Kolkata")

    conflicts = detect_conflicts(req_start, req_end, "Asia/Kolkata", existing)
    assert len(conflicts) == 1
    assert conflicts[0].event_id == "e1"
    assert conflicts[0].owner_email == "rohitags2004@gmail.com"
    assert conflicts[0].owner_name == "User A"
    assert "02:30 PM" in conflicts[0].display_range


def test_cross_timezone_overlap_ist_and_utc():
    """14:30-15:30 IST equals 09:00-10:00 UTC and must detect overlap cleanly."""
    existing = [
        _make_event(
            "e1",
            "IST Standup",
            "2026-12-10T14:30:00+05:30",
            "2026-12-10T15:30:00+05:30",
            tz="Asia/Kolkata",
        )
    ]
    # 09:15-10:15 UTC == 14:45-15:45 IST -> overlaps!
    req_start = parse_datetime_in_tz("2026-12-10T09:15:00Z", "UTC")
    req_end = parse_datetime_in_tz("2026-12-10T10:15:00Z", "UTC")

    conflicts = detect_conflicts(req_start, req_end, "UTC", existing)
    assert len(conflicts) == 1
    assert conflicts[0].title == "IST Standup"


def test_exclude_self_on_patch_edit():
    """Rescheduling an event into part of its own old time must exclude itself."""
    existing = [
        _make_event("e1", "Design Sync", "2026-12-10T14:00:00+05:30", "2026-12-10T15:00:00+05:30"),
        _make_event("e2", "Late Sync", "2026-12-10T16:00:00+05:30", "2026-12-10T17:00:00+05:30"),
    ]
    # Shift e1 from 14:00-15:00 to 14:30-15:30 (overlaps old e1, not e2)
    req_start = parse_datetime_in_tz("2026-12-10T14:30:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T15:30:00+05:30", "Asia/Kolkata")

    assert detect_conflicts(req_start, req_end, "Asia/Kolkata", existing, exclude_event_id="e1") == []


def test_all_day_event_blocks_day_without_crashing():
    """All-day Google Calendar events (YYYY-MM-DD) should be parsed cleanly."""
    existing = [
        _make_event(
            "all_day",
            "Team Offsite",
            "2026-12-10",
            "2026-12-11",
            tz="Asia/Kolkata",
            is_all_day=True,
        )
    ]
    req_start = parse_datetime_in_tz("2026-12-10T10:00:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T11:00:00+05:30", "Asia/Kolkata")
    conflicts = detect_conflicts(req_start, req_end, "Asia/Kolkata", existing)
    assert len(conflicts) == 1
    assert conflicts[0].title == "Team Offsite"


def test_alternative_slots_generated_same_day_working_hours():
    """When 2:00-3:00 PM conflicts with 2:30-3:30 PM, suggest >=2 valid same-day working-hour slots."""
    existing = [
        _make_event("e1", "User A Call", "2026-12-10T14:30:00+05:30", "2026-12-10T15:30:00+05:30")
    ]
    req_start = parse_datetime_in_tz("2026-12-10T14:00:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T15:00:00+05:30", "Asia/Kolkata")
    fixed_now = datetime(2026, 12, 10, 8, 0, tzinfo=IST).astimezone(timezone.utc)

    alts = find_alternative_slots(
        req_start=req_start,
        req_end=req_end,
        tz_name="Asia/Kolkata",
        existing_events=existing,
        work_start_hour=9,
        work_end_hour=18,
        min_suggestions=2,
        now=fixed_now,
    )
    assert len(alts) >= 2
    assert all(a.is_same_day for a in alts)
    # Verify none of the suggested slots conflict with existing events or fall outside 09:00-18:00
    for alt in alts:
        s = parse_datetime_in_tz(alt.start_time, "Asia/Kolkata")
        e = parse_datetime_in_tz(alt.end_time, "Asia/Kolkata")
        assert 9 <= s.hour and (e.hour < 18 or (e.hour == 18 and e.minute == 0))
        assert detect_conflicts(s, e, "Asia/Kolkata", existing) == []


def test_alternative_slots_spill_to_next_day_if_day_is_full():
    """If the entire remaining workday is booked, fallback cleanly to next day working hours."""
    existing = [
        _make_event("full", "All Day Sprint", "2026-12-10T09:00:00+05:30", "2026-12-10T18:00:00+05:30")
    ]
    req_start = parse_datetime_in_tz("2026-12-10T11:00:00+05:30", "Asia/Kolkata")
    req_end = parse_datetime_in_tz("2026-12-10T12:00:00+05:30", "Asia/Kolkata")
    fixed_now = datetime(2026, 12, 10, 8, 0, tzinfo=IST).astimezone(timezone.utc)

    alts = find_alternative_slots(
        req_start=req_start,
        req_end=req_end,
        tz_name="Asia/Kolkata",
        existing_events=existing,
        now=fixed_now,
    )
    assert len(alts) >= 2
    assert all(not a.is_same_day for a in alts)
    for alt in alts:
        s = parse_datetime_in_tz(alt.start_time, "Asia/Kolkata")
        assert s.date().isoformat() == "2026-12-11"


def test_validate_time_range_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="strictly after"):
        validate_time_range("2026-12-10T15:00:00", "2026-12-10T15:00:00", "Asia/Kolkata")

    with pytest.raises(ValueError, match="Invalid IANA timezone"):
        validate_time_range("2026-12-10T14:00:00", "2026-12-10T15:00:00", "Mars/Olympus")


def test_intervals_overlap_symmetry():
    t1 = parse_datetime_in_tz("2026-12-10T10:00:00+05:30", "Asia/Kolkata")
    t2 = parse_datetime_in_tz("2026-12-10T11:00:00+05:30", "Asia/Kolkata")
    t3 = parse_datetime_in_tz("2026-12-10T10:30:00+05:30", "Asia/Kolkata")
    t4 = parse_datetime_in_tz("2026-12-10T12:00:00+05:30", "Asia/Kolkata")
    assert intervals_overlap(t1, t2, t3, t4) is True
    assert intervals_overlap(t3, t4, t1, t2) is True
