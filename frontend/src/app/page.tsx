"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSession, signIn } from "next-auth/react";
import { CalendarGrid } from "@/components/CalendarGrid";
import { ConflictLogDrawer } from "@/components/ConflictLogDrawer";
import { EventModal } from "@/components/EventModal";
import { Header } from "@/components/Header";
import {
  addDaysToDateKey,
  formatDateHeader,
  getDateKeyInTz,
  getWeekDateKeys,
} from "@/lib/dateUtils";
import type { AuthUserStatus, CalendarEvent, ConflictLogEntry } from "@/lib/types";

const DEFAULT_TZ = process.env.NEXT_PUBLIC_DEFAULT_TIMEZONE || "Asia/Kolkata";

export default function CalendarWorkspacePage() {
  const { data: session } = useSession();

  const [timezone, setTimezone] = useState(DEFAULT_TZ);
  const [viewMode, setViewMode] = useState<"week" | "day">("week");
  const [anchorDateKey, setAnchorDateKey] = useState(() =>
    getDateKeyInTz(new Date().toISOString(), DEFAULT_TZ)
  );

  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [conflicts, setConflicts] = useState<ConflictLogEntry[]>([]);
  const [userStatuses, setUserStatuses] = useState<AuthUserStatus[]>([]);
  const [isSyncing, setIsSyncing] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<"create" | "edit">("create");
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null);
  const [slotDateKey, setSlotDateKey] = useState(anchorDateKey);
  const [slotStartTime, setSlotStartTime] = useState("10:00");
  const [slotEndTime, setSlotEndTime] = useState("11:00");
  const [drawerOpen, setDrawerOpen] = useState(false);

  const todayDateKey = useMemo(
    () => getDateKeyInTz(new Date().toISOString(), timezone),
    [timezone]
  );

  const visibleDates = useMemo(() => {
    if (viewMode === "day") return [anchorDateKey];
    return getWeekDateKeys(anchorDateKey);
  }, [anchorDateKey, viewMode]);

  const currentLabel = useMemo(() => {
    if (visibleDates.length === 1) {
      return formatDateHeader(visibleDates[0]).full;
    }
    const first = formatDateHeader(visibleDates[0]).full;
    const last = formatDateHeader(visibleDates[visibleDates.length - 1]).full;
    return `${first} – ${last}`;
  }, [visibleDates]);

  const fetchCalendarData = useCallback(async () => {
    setIsSyncing(true);
    try {
      const startDate = addDaysToDateKey(visibleDates[0], -1);
      const endDate = addDaysToDateKey(visibleDates[visibleDates.length - 1], 1);
      const qs = new URLSearchParams({
        start: `${startDate}T00:00:00`,
        end: `${endDate}T23:59:59`,
        tz: timezone,
      });

      const [evRes, confRes, statusRes] = await Promise.all([
        fetch(`/api/calendar/events?${qs.toString()}`, { cache: "no-store" }),
        fetch("/api/calendar/conflicts", { cache: "no-store" }),
        fetch("/api/calendar/status", { cache: "no-store" }),
      ]);

      if (evRes.ok) {
        const evData = await evRes.json();
        setEvents(evData.events || []);
        setFetchError(null);
      } else {
        const errData = await evRes.json().catch(() => ({}));
        setFetchError(errData.detail || "Unable to sync events from backend.");
      }

      if (confRes.ok) {
        const confData = await confRes.json();
        setConflicts(confData.items || []);
      }

      if (statusRes.ok) {
        const stData = await statusRes.json();
        setUserStatuses(stData.users || []);
      }

      setLastSyncedAt(
        new Intl.DateTimeFormat("en-US", {
          hour: "numeric",
          minute: "2-digit",
          second: "2-digit",
          hour12: true,
        }).format(new Date())
      );
    } catch (err) {
      setFetchError(`Sync error: ${String(err)}`);
    } finally {
      setIsSyncing(false);
    }
  }, [visibleDates, timezone]);

  useEffect(() => {
    fetchCalendarData();
    const interval = setInterval(fetchCalendarData, 4000);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        fetchCalendarData();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [fetchCalendarData]);

  function handleNavigate(dir: -1 | 0 | 1) {
    if (dir === 0) {
      setAnchorDateKey(todayDateKey);
      return;
    }
    const step = viewMode === "week" ? 7 : 1;
    setAnchorDateKey((prev) => addDaysToDateKey(prev, dir * step));
  }

  function openCreateForSlot(dateKey: string, hour: number) {
    const startH = String(hour).padStart(2, "0");
    const endH = String(Math.min(23, hour + 1)).padStart(2, "0");
    setModalMode("create");
    setSelectedEvent(null);
    setSlotDateKey(dateKey);
    setSlotStartTime(`${startH}:00`);
    setSlotEndTime(`${endH}:00`);
    setModalOpen(true);
  }

  function openNewEventDefault() {
    setModalMode("create");
    setSelectedEvent(null);
    setSlotDateKey(anchorDateKey);
    setSlotStartTime("14:00");
    setSlotEndTime("15:00");
    setModalOpen(true);
  }

  function openEditEvent(event: CalendarEvent) {
    setModalMode("edit");
    setSelectedEvent(event);
    setModalOpen(true);
  }

  const anyUserAuthorized = userStatuses.some((u) => u.connected);

  return (
    <div className="min-h-screen bg-slate-50">
      <Header
        currentLabel={currentLabel}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        onNavigate={handleNavigate}
        timezone={timezone}
        onTimezoneChange={setTimezone}
        isSyncing={isSyncing}
        lastSyncedAt={lastSyncedAt}
        onManualRefresh={fetchCalendarData}
        onNewEvent={openNewEventDefault}
        onToggleConflicts={() => setDrawerOpen(true)}
        conflictCount={conflicts.length}
        userEmail={session?.user?.email}
        userName={session?.user?.name}
        userStatuses={userStatuses}
      />

      <main className="mx-auto max-w-[1440px] space-y-4 px-4 py-5 sm:px-6">
        {/* Status / OAuth helper banner */}
        {!anyUserAuthorized && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs text-indigo-900">
            <div>
              <span className="font-semibold">Initial Calendar Authorization Needed:</span>{" "}
              Sign in once with Google (User A or User B) so the backend can synchronize events with your shared Google Calendar.
            </div>
            <button
              type="button"
              onClick={() => signIn("google")}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700"
            >
              Authorize with Google
            </button>
          </div>
        )}

        {fetchError && anyUserAuthorized && (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
            {fetchError}
          </div>
        )}

        {/* Quick Legend & Tips */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <div className="flex flex-wrap items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" />
              User A ({process.env.NEXT_PUBLIC_USER_A_EMAIL || "User A"})
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
              User B ({process.env.NEXT_PUBLIC_USER_B_EMAIL || "User B"})
            </span>
            <span className="hidden text-slate-400 sm:inline">
              · Shaded bands mark non-working hours (before 9 AM / after 6 PM)
            </span>
          </div>
          <div>
            Click any empty time cell to book, or click an event to edit/delete.
          </div>
        </div>

        <CalendarGrid
          dates={visibleDates}
          events={events}
          timezone={timezone}
          todayDateKey={todayDateKey}
          onSelectSlot={openCreateForSlot}
          onSelectEvent={openEditEvent}
        />
      </main>

      <EventModal
        isOpen={modalOpen}
        mode={modalMode}
        initialEvent={selectedEvent}
        initialDateKey={slotDateKey}
        initialStartTime={slotStartTime}
        initialEndTime={slotEndTime}
        defaultTimezone={timezone}
        isAuthenticated={Boolean(session?.user?.email)}
        onClose={() => setModalOpen(false)}
        onSaved={fetchCalendarData}
      />

      <ConflictLogDrawer
        isOpen={drawerOpen}
        logs={conflicts}
        timezone={timezone}
        onClose={() => setDrawerOpen(false)}
      />
    </div>
  );
}
