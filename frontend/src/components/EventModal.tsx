"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Sparkles, Trash2, X } from "lucide-react";
import {
  SUPPORTED_TIMEZONES,
  buildIsoInTz,
  getDateKeyInTz,
  getTimePartsInTz,
} from "@/lib/dateUtils";
import type { AlternativeSlot, CalendarEvent, ConflictPayload } from "@/lib/types";

interface EventModalProps {
  isOpen: boolean;
  mode: "create" | "edit";
  initialEvent?: CalendarEvent | null;
  initialDateKey: string;
  initialStartTime: string;
  initialEndTime: string;
  defaultTimezone: string;
  isAuthenticated: boolean;
  onClose: () => void;
  onSaved: () => void;
}

function toHHMM(isoStr: string, tz: string): string {
  const { hour, minute } = getTimePartsInTz(isoStr, tz);
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

export function EventModal({
  isOpen,
  mode,
  initialEvent,
  initialDateKey,
  initialStartTime,
  initialEndTime,
  defaultTimezone,
  isAuthenticated,
  onClose,
  onSaved,
}: EventModalProps) {
  const [title, setTitle] = useState("");
  const [dateKey, setDateKey] = useState(initialDateKey);
  const [startTime, setStartTime] = useState(initialStartTime);
  const [endTime, setEndTime] = useState(initialEndTime);
  const [timezone, setTimezone] = useState(defaultTimezone);
  const [description, setDescription] = useState("");

  const [conflict, setConflict] = useState<ConflictPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [checkingConflict, setCheckingConflict] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    setConflict(null);
    if (mode === "edit" && initialEvent) {
      const tz = initialEvent.timezone || defaultTimezone;
      setTitle(initialEvent.title);
      setTimezone(tz);
      setDateKey(getDateKeyInTz(initialEvent.start_time, tz));
      setStartTime(toHHMM(initialEvent.start_time, tz));
      setEndTime(toHHMM(initialEvent.end_time, tz));
      setDescription(initialEvent.description || "");
    } else {
      setTitle("");
      setTimezone(defaultTimezone);
      setDateKey(initialDateKey);
      setStartTime(initialStartTime);
      setEndTime(initialEndTime);
      setDescription("");
    }
  }, [isOpen, mode, initialEvent, initialDateKey, initialStartTime, initialEndTime, defaultTimezone]);

  // Proactive real-time conflict check whenever date/time/timezone changes
  useEffect(() => {
    if (!isOpen || !dateKey || !startTime || !endTime) return;
    if (endTime <= startTime) return;

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setCheckingConflict(true);
      try {
        const res = await fetch("/api/calendar/check-conflict", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            start_time: buildIsoInTz(dateKey, startTime, timezone),
            end_time: buildIsoInTz(dateKey, endTime, timezone),
            timezone,
            exclude_event_id: mode === "edit" ? initialEvent?.id : undefined,
          }),
        });
        if (res.ok) {
          const data: ConflictPayload = await res.json();
          setConflict(data.has_conflict ? data : null);
        }
      } catch {
        // Ignore aborted or transient preview checks
      } finally {
        setCheckingConflict(false);
      }
    }, 300);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [isOpen, dateKey, startTime, endTime, timezone, mode, initialEvent?.id]);

  if (!isOpen) return null;

  async function submitEvent(overrideStartIso?: string, overrideEndIso?: string, overrideTz?: string) {
    setError(null);
    const activeTz = overrideTz || timezone;
    const startIso = overrideStartIso || buildIsoInTz(dateKey, startTime, activeTz);
    const endIso = overrideEndIso || buildIsoInTz(dateKey, endTime, activeTz);

    if (!title.trim()) {
      setError("Please enter an event title.");
      return;
    }
    if (new Date(endIso) <= new Date(startIso)) {
      setError("End time must be strictly after start time.");
      return;
    }

    setSubmitting(true);
    try {
      const endpoint =
        mode === "edit" && initialEvent
          ? `/api/calendar/events/${encodeURIComponent(initialEvent.id)}`
          : "/api/calendar/events";
      const method = mode === "edit" ? "PATCH" : "POST";

      const res = await fetch(endpoint, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: title.trim(),
          start_time: startIso,
          end_time: endIso,
          timezone: activeTz,
          description: description.trim(),
        }),
      });
      const data = await res.json();

      if (res.status === 409) {
        setConflict(data);
        return;
      }
      if (!res.ok) {
        setError(data.detail || "Unable to save event.");
        return;
      }

      onSaved();
      onClose();
    } catch (err) {
      setError(`Network error: ${String(err)}`);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSelectAlternative(alt: AlternativeSlot) {
    const newDate = getDateKeyInTz(alt.start_time, alt.timezone);
    const newStart = toHHMM(alt.start_time, alt.timezone);
    const newEnd = toHHMM(alt.end_time, alt.timezone);
    setDateKey(newDate);
    setStartTime(newStart);
    setEndTime(newEnd);
    setTimezone(alt.timezone);
    setConflict(null);
    if (title.trim() && isAuthenticated) {
      await submitEvent(alt.start_time, alt.end_time, alt.timezone);
    }
  }

  async function handleDelete() {
    if (!initialEvent) return;
    setDeleting(true);
    setError(null);
    try {
      const res = await fetch(`/api/calendar/events/${encodeURIComponent(initialEvent.id)}`, {
        method: "DELETE",
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail || "Failed to delete event.");
        return;
      }
      onSaved();
      onClose();
    } catch (err) {
      setError(`Delete failed: ${String(err)}`);
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              {mode === "create" ? "Schedule Shared Event" : "Edit Shared Event"}
            </h2>
            {mode === "edit" && initialEvent && (
              <p className="text-xs text-slate-500">
                Booked by {initialEvent.creator_name} ({initialEvent.creator_email})
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-200/60 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitEvent();
          }}
          className="space-y-4 p-5"
        >
          {!isAuthenticated && (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-2.5 text-xs text-indigo-800">
              Sign in with Google using the button in the top-right header to create, edit, or delete events under your account.
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Event Title
            </label>
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Design Sync or Architecture Review"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Date</label>
              <input
                type="date"
                required
                value={dateKey}
                onChange={(e) => setDateKey(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Time Zone
              </label>
              <select
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              >
                {SUPPORTED_TIMEZONES.map((tz) => (
                  <option key={tz.value} value={tz.value}>
                    {tz.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Start Time
              </label>
              <input
                type="time"
                required
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                End Time
              </label>
              <input
                type="time"
                required
                value={endTime}
                onChange={(e) => setEndTime(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          {/* Conflict Warning + 1-Click Alternative Slots */}
          {checkingConflict && !conflict && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Clock className="h-3.5 w-3.5 animate-spin text-indigo-500" />
              Checking shared calendar availability...
            </div>
          )}

          {!checkingConflict && !conflict && dateKey && startTime && endTime && endTime > startTime && (
            <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
              Slot is open across all shared calendar users.
            </div>
          )}

          {conflict && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3.5">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <div className="space-y-1">
                  <div className="text-xs font-bold text-rose-900">
                    Scheduling Conflict Detected
                  </div>
                  <p className="text-xs text-rose-800">{conflict.message}</p>
                  {conflict.conflicting_events?.map((c) => (
                    <div
                      key={c.event_id}
                      className="rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-rose-900"
                    >
                      <span className="font-semibold">{c.title}</span> ·{" "}
                      <span>{c.owner_name}</span> ({c.display_range})
                    </div>
                  ))}
                </div>
              </div>

              {conflict.alternatives?.length > 0 && (
                <div className="mt-3 border-t border-rose-200/80 pt-2.5">
                  <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold text-rose-900">
                    <Sparkles className="h-3.5 w-3.5 text-amber-600" />
                    One-click open slots (click to apply{title.trim() && isAuthenticated ? " & book" : ""}):
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {conflict.alternatives.map((alt) => (
                      <button
                        key={alt.start_time}
                        type="button"
                        disabled={submitting}
                        onClick={() => handleSelectAlternative(alt)}
                        className="rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-indigo-700 shadow-2xs transition hover:border-indigo-400 hover:bg-indigo-50"
                      >
                        {alt.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Description (optional)
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Agenda or meeting notes..."
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
              {error}
            </div>
          )}

          <div className="flex items-center justify-between border-t border-slate-100 pt-3">
            {mode === "edit" ? (
              <button
                type="button"
                disabled={!isAuthenticated || deleting || submitting}
                onClick={handleDelete}
                className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
              >
                <Trash2 className="h-3.5 w-3.5" />
                {deleting ? "Deleting..." : "Delete Event"}
              </button>
            ) : (
              <div />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={!isAuthenticated || submitting || deleting}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting
                  ? "Saving..."
                  : mode === "create"
                    ? "Book Event"
                    : "Save Changes"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
