"""Timezone-aware conflict detection and smart alternative slot suggestion engine."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models import AlternativeSlotOut, CalendarEventOut, ConflictingSlotInfo

UTC = timezone.utc


def get_zoneinfo(tz_name: str) -> ZoneInfo:
    """Validate and return a ZoneInfo object for an IANA timezone name."""
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError) as exc:
        raise ValueError(f"Invalid IANA timezone: '{tz_name}'") from exc


def parse_datetime_in_tz(iso_str: str, tz_name: str) -> datetime:
    """Parse an ISO-8601 datetime string into a timezone-aware datetime.

    If `iso_str` has no explicit UTC offset, `tz_name` is attached.
    If `iso_str` has an explicit offset (including 'Z'), it is preserved.
    """
    tz = get_zoneinfo(tz_name)
    cleaned = iso_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 datetime: '{iso_str}'") from exc

    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt


def validate_time_range(start_str: str, end_str: str, tz_name: str) -> tuple[datetime, datetime, ZoneInfo]:
    """Parse and validate that start < end in the specified timezone."""
    tz = get_zoneinfo(tz_name)
    start_dt = parse_datetime_in_tz(start_str, tz_name)
    end_dt = parse_datetime_in_tz(end_str, tz_name)
    if end_dt <= start_dt:
        raise ValueError("End time must be strictly after start time.")
    return start_dt, end_dt, tz


def parse_event_bounds(event: CalendarEventOut, fallback_tz: str) -> tuple[datetime, datetime]:
    """Extract timezone-aware (start, end) bounds from a CalendarEventOut."""
    event_tz = event.timezone or fallback_tz
    if event.is_all_day or ("T" not in event.start_time and len(event.start_time) == 10):
        tz = get_zoneinfo(event_tz)
        start_d = date.fromisoformat(event.start_time[:10])
        end_d = date.fromisoformat(event.end_time[:10])
        start_dt = datetime.combine(start_d, time.min, tzinfo=tz)
        end_dt = datetime.combine(end_d, time.min, tzinfo=tz)
        return start_dt, end_dt
    return (
        parse_datetime_in_tz(event.start_time, event_tz),
        parse_datetime_in_tz(event.end_time, event_tz),
    )


def intervals_overlap(
    start_a: datetime,
    end_a: datetime,
    start_b: datetime,
    end_b: datetime,
) -> bool:
    """Return True iff half-open intervals [start_a, end_a) and [start_b, end_b) overlap.

    Exact back-to-back boundaries (e.g. 14:00-15:00 and 15:00-16:00) return False.
    """
    a_s = start_a.astimezone(UTC)
    a_e = end_a.astimezone(UTC)
    b_s = start_b.astimezone(UTC)
    b_e = end_b.astimezone(UTC)
    return a_s < b_e and b_s < a_e


def format_time_range(start_dt: datetime, end_dt: datetime, tz: ZoneInfo) -> str:
    """Format a datetime range cleanly in local timezone, e.g., '02:30 PM - 03:30 PM IST'."""
    local_start = start_dt.astimezone(tz)
    local_end = end_dt.astimezone(tz)
    tz_abbr = local_start.tzname() or str(tz)
    if local_start.date() == local_end.date():
        return f"{local_start.strftime('%I:%M %p')} – {local_end.strftime('%I:%M %p')} {tz_abbr}"
    return (
        f"{local_start.strftime('%b %d %I:%M %p')} – "
        f"{local_end.strftime('%b %d %I:%M %p')} {tz_abbr}"
    )


def detect_conflicts(
    req_start: datetime,
    req_end: datetime,
    tz_name: str,
    existing_events: list[CalendarEventOut],
    exclude_event_id: Optional[str] = None,
) -> list[ConflictingSlotInfo]:
    """Return all existing events that overlap [req_start, req_end)."""
    tz = get_zoneinfo(tz_name)
    conflicts: list[ConflictingSlotInfo] = []

    for event in existing_events:
        if exclude_event_id and event.id == exclude_event_id:
            continue
        ev_start, ev_end = parse_event_bounds(event, tz_name)
        if intervals_overlap(req_start, req_end, ev_start, ev_end):
            conflicts.append(
                ConflictingSlotInfo(
                    event_id=event.id,
                    title=event.title,
                    owner_email=event.creator_email,
                    owner_name=event.creator_name,
                    start_time=ev_start.astimezone(tz).isoformat(),
                    end_time=ev_end.astimezone(tz).isoformat(),
                    display_range=format_time_range(ev_start, ev_end, tz),
                )
            )
    conflicts.sort(key=lambda c: c.start_time)
    return conflicts


def _merge_busy_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Sort and merge overlapping or adjacent busy intervals."""
    if not intervals:
        return []
    sorted_iv = sorted((s.astimezone(UTC), e.astimezone(UTC)) for s, e in intervals if e > s)
    if not sorted_iv:
        return []
    merged: list[tuple[datetime, datetime]] = [sorted_iv[0]]
    for start, end in sorted_iv[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _free_gaps_in_window(
    window_start: datetime,
    window_end: datetime,
    busy_intervals: list[tuple[datetime, datetime]],
    min_duration: timedelta,
) -> list[tuple[datetime, datetime]]:
    """Compute free gaps of at least `min_duration` inside [window_start, window_end]."""
    w_start = window_start.astimezone(UTC)
    w_end = window_end.astimezone(UTC)
    if w_end - w_start < min_duration:
        return []

    clipped = [
        (max(w_start, b_s), min(w_end, b_e))
        for b_s, b_e in busy_intervals
        if b_e > w_start and b_s < w_end
    ]
    merged = _merge_busy_intervals(clipped)

    gaps: list[tuple[datetime, datetime]] = []
    cursor = w_start
    for b_s, b_e in merged:
        if b_s > cursor and (b_s - cursor) >= min_duration:
            gaps.append((cursor, b_s))
        cursor = max(cursor, b_e)
    if w_end > cursor and (w_end - cursor) >= min_duration:
        gaps.append((cursor, w_end))
    return gaps


def _round_up_to_step(dt: datetime, step_minutes: int = 30) -> datetime:
    """Round a UTC datetime up to the next `step_minutes` boundary if not already aligned."""
    remainder = dt.minute % step_minutes
    if remainder == 0 and dt.second == 0 and dt.microsecond == 0:
        return dt
    delta = step_minutes - remainder
    return (dt + timedelta(minutes=delta)).replace(second=0, microsecond=0)


def find_alternative_slots(
    req_start: datetime,
    req_end: datetime,
    tz_name: str,
    existing_events: list[CalendarEventOut],
    exclude_event_id: Optional[str] = None,
    work_start_hour: int = 9,
    work_end_hour: int = 18,
    min_suggestions: int = 2,
    max_suggestions: int = 4,
    now: Optional[datetime] = None,
) -> list[AlternativeSlotOut]:
    """Compute conflict-free alternative slots of the same duration within working hours.

    Prioritizes same-day slots closest to the originally requested start time.
    If fewer than `min_suggestions` slots fit on the requested day, searches subsequent
    days (up to 3 days ahead) and marks them `is_same_day=False`.
    """
    tz = get_zoneinfo(tz_name)
    duration = req_end - req_start
    if duration <= timedelta(0):
        return []

    current_time = (now or datetime.now(UTC)).astimezone(UTC)
    req_local_start = req_start.astimezone(tz)
    req_date = req_local_start.date()

    busy: list[tuple[datetime, datetime]] = []
    for event in existing_events:
        if exclude_event_id and event.id == exclude_event_id:
            continue
        busy.append(parse_event_bounds(event, tz_name))

    suggestions: list[AlternativeSlotOut] = []
    seen_starts: set[datetime] = set()

    for day_offset in range(0, 4):
        target_date = req_date + timedelta(days=day_offset)
        is_same_day = day_offset == 0

        day_start_local = datetime.combine(target_date, time(work_start_hour, 0), tzinfo=tz)
        day_end_local = datetime.combine(target_date, time(work_end_hour, 0), tzinfo=tz)

        effective_start_utc = max(day_start_local.astimezone(UTC), _round_up_to_step(current_time, 15))
        if effective_start_utc >= day_end_local.astimezone(UTC):
            continue

        gaps = _free_gaps_in_window(
            effective_start_utc,
            day_end_local.astimezone(UTC),
            busy,
            duration,
        )
        if not gaps:
            continue

        # Collect candidate start times within each gap
        day_candidates: list[datetime] = []
        for gap_start, gap_end in gaps:
            # Always include the immediate gap start (e.g., right after a meeting ends at 3:30 PM)
            day_candidates.append(gap_start)
            # Also include clean 30-min intervals inside large gaps so we can offer multiple slots
            cursor = _round_up_to_step(gap_start, 30)
            while cursor + duration <= gap_end:
                if cursor != gap_start:
                    day_candidates.append(cursor)
                cursor += timedelta(minutes=30)

        # Rank same-day candidates by closeness to originally requested start time
        req_start_utc = req_start.astimezone(UTC)
        day_candidates.sort(key=lambda s: (abs((s - req_start_utc).total_seconds()), s))

        for cand_start_utc in day_candidates:
            # Keep suggestions distinct and non-overlapping with already selected suggestions
            if any(abs((cand_start_utc - s).total_seconds()) < duration.total_seconds() for s in seen_starts):
                continue

            cand_end_utc = cand_start_utc + duration
            cand_start_local = cand_start_utc.astimezone(tz)
            cand_end_local = cand_end_utc.astimezone(tz)
            time_str = format_time_range(cand_start_local, cand_end_local, tz)
            day_prefix = "" if is_same_day else f"{cand_start_local.strftime('%a %b %d')}, "

            seen_starts.add(cand_start_utc)
            suggestions.append(
                AlternativeSlotOut(
                    start_time=cand_start_local.isoformat(),
                    end_time=cand_end_local.isoformat(),
                    timezone=tz_name,
                    label=f"{day_prefix}{time_str}",
                    is_same_day=is_same_day,
                )
            )
            if len(suggestions) >= max_suggestions:
                break

        # If we already have enough same-day options, don't spill over to next days
        if is_same_day and len(suggestions) >= min_suggestions:
            break
        if len(suggestions) >= min_suggestions and not is_same_day:
            break

    # Sort returned suggestions chronologically for clean UX presentation
    suggestions.sort(key=lambda s: s.start_time)
    return suggestions[:max_suggestions]
