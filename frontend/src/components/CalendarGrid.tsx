"use client";

import { useMemo } from "react";
import {
  formatDateHeader,
  formatTimeInTz,
  getDateKeyInTz,
  getTimePartsInTz,
  getUserVisualStyle,
} from "@/lib/dateUtils";
import type { CalendarEvent } from "@/lib/types";

interface CalendarGridProps {
  dates: string[];
  events: CalendarEvent[];
  timezone: string;
  todayDateKey: string;
  onSelectSlot: (dateKey: string, hour: number) => void;
  onSelectEvent: (event: CalendarEvent) => void;
}

const START_HOUR = 7;
const END_HOUR = 21; // 7 AM to 9 PM visible grid
const HOUR_HEIGHT = 60; // px per hour

function formatHourLabel(hour: number): string {
  if (hour === 0) return "12 AM";
  if (hour < 12) return `${hour} AM`;
  if (hour === 12) return "12 PM";
  return `${hour - 12} PM`;
}

export function CalendarGrid({
  dates,
  events,
  timezone,
  todayDateKey,
  onSelectSlot,
  onSelectEvent,
}: CalendarGridProps) {
  const hours = useMemo(
    () => Array.from({ length: END_HOUR - START_HOUR }, (_, i) => START_HOUR + i),
    []
  );

  const eventsByDate = useMemo(() => {
    const grouped: Record<string, CalendarEvent[]> = {};
    for (const d of dates) grouped[d] = [];
    for (const ev of events) {
      const dateKey = getDateKeyInTz(ev.start_time, timezone);
      if (grouped[dateKey]) {
        grouped[dateKey].push(ev);
      }
    }
    return grouped;
  }, [dates, events, timezone]);

  const nowParts = useMemo(
    () => getTimePartsInTz(new Date().toISOString(), timezone),
    [timezone]
  );
  const nowTopPx =
    ((nowParts.totalMinutes - START_HOUR * 60) / 60) * HOUR_HEIGHT;
  const showNowLine =
    nowParts.totalMinutes >= START_HOUR * 60 && nowParts.totalMinutes <= END_HOUR * 60;

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-300 bg-white shadow-xs">
      {/* Column Day Headers */}
      <div
        className="grid border-b border-slate-300 bg-slate-100/80"
        style={{
          gridTemplateColumns: `68px repeat(${dates.length}, minmax(110px, 1fr))`,
        }}
      >
        <div className="border-r border-slate-300 px-2 py-3 text-center text-[11px] font-semibold text-slate-600">
          {timezone.split("/").pop()?.replace("_", " ")}
        </div>
        {dates.map((dateKey) => {
          const { weekday, dayNum } = formatDateHeader(dateKey);
          const isToday = dateKey === todayDateKey;
          return (
            <div
              key={dateKey}
              className={`border-r border-slate-300 px-2 py-2.5 text-center last:border-r-0 ${
                isToday ? "bg-indigo-50/70" : ""
              }`}
            >
              <div
                className={`text-[11px] font-semibold uppercase tracking-wide ${
                  isToday ? "text-indigo-600" : "text-slate-500"
                }`}
              >
                {weekday}
              </div>
              <div
                className={`mx-auto mt-0.5 flex h-7 w-7 items-center justify-center rounded-full text-sm font-bold ${
                  isToday ? "bg-indigo-600 text-white" : "text-slate-800"
                }`}
              >
                {dayNum}
              </div>
            </div>
          );
        })}
      </div>

      {/* All-day row (if any all-day events exist in view) */}
      {dates.some((d) => eventsByDate[d]?.some((e) => e.is_all_day)) && (
        <div
          className="grid border-b border-slate-300 bg-slate-50/60"
          style={{
            gridTemplateColumns: `68px repeat(${dates.length}, minmax(110px, 1fr))`,
          }}
        >
          <div className="border-r border-slate-300 px-2 py-2 text-right text-[10px] font-semibold text-slate-600">
            All day
          </div>
          {dates.map((dateKey) => {
            const allDayEvents = (eventsByDate[dateKey] || []).filter((e) => e.is_all_day);
            return (
              <div
                key={dateKey}
                className="flex flex-col gap-1 border-r border-slate-300 p-1 last:border-r-0"
              >
                {allDayEvents.map((ev) => {
                  const style = getUserVisualStyle(ev.creator_email);
                  return (
                    <button
                      key={ev.id}
                      type="button"
                      onClick={() => onSelectEvent(ev)}
                      className={`truncate rounded-md border px-2 py-1 text-left text-[11px] font-semibold ${style.cardBg} ${style.cardBorder}`}
                    >
                      {ev.title}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}

      {/* Hourly Grid */}
      <div className="max-h-[72vh] overflow-y-auto">
        <div
          className="relative grid"
          style={{
            gridTemplateColumns: `68px repeat(${dates.length}, minmax(110px, 1fr))`,
            height: `${hours.length * HOUR_HEIGHT}px`,
          }}
        >
          {/* Left Time Axis */}
          <div className="border-r border-slate-300 bg-slate-50/70">
            {hours.map((hour) => (
              <div
                key={hour}
                style={{ height: `${HOUR_HEIGHT}px` }}
                className="relative border-b border-slate-300 pr-2 text-right"
              >
                <span className="-top-2 relative text-[11px] font-semibold text-slate-600">
                  {formatHourLabel(hour)}
                </span>
              </div>
            ))}
          </div>

          {/* Day Columns */}
          {dates.map((dateKey) => {
            const isToday = dateKey === todayDateKey;
            const timedEvents = (eventsByDate[dateKey] || []).filter((e) => !e.is_all_day);

            return (
              <div
                key={dateKey}
                className="relative border-r border-slate-300 last:border-r-0"
              >
                {/* Hour Slot Cells */}
                {hours.map((hour) => {
                  const outsideWorkHours = hour < 9 || hour >= 18;
                  return (
                    <button
                      key={hour}
                      type="button"
                      onClick={() => onSelectSlot(dateKey, hour)}
                      style={{ height: `${HOUR_HEIGHT}px` }}
                      className={`block w-full border-b border-slate-300 text-left transition hover:bg-indigo-50/50 ${
                        outsideWorkHours ? "bg-slate-100/75" : "bg-white"
                      }`}
                      title={`Click to schedule at ${formatHourLabel(hour)}`}
                    />
                  );
                })}

                {/* Current Time Line */}
                {isToday && showNowLine && (
                  <div
                    className="pointer-events-none absolute right-0 left-0 z-20 flex items-center"
                    style={{ top: `${nowTopPx}px` }}
                  >
                    <span className="-ml-1.5 h-2.5 w-2.5 rounded-full bg-rose-500" />
                    <div className="h-[2px] w-full bg-rose-500" />
                  </div>
                )}

                {/* Event Cards */}
                {timedEvents.map((ev) => {
                  const startParts = getTimePartsInTz(ev.start_time, timezone);
                  const endParts = getTimePartsInTz(ev.end_time, timezone);
                  const startMin = Math.max(START_HOUR * 60, startParts.totalMinutes);
                  const endMin = Math.min(END_HOUR * 60, Math.max(startMin + 25, endParts.totalMinutes));
                  const topPx = ((startMin - START_HOUR * 60) / 60) * HOUR_HEIGHT;
                  const heightPx = Math.max(28, ((endMin - startMin) / 60) * HOUR_HEIGHT - 2);
                  const style = getUserVisualStyle(ev.creator_email);

                  const sourceTag =
                    ev.source === "mcp"
                      ? "MCP"
                      : ev.source === "web"
                        ? "Web"
                        : "GCal";

                  return (
                    <button
                      key={ev.id}
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectEvent(ev);
                      }}
                      style={{ top: `${topPx + 1}px`, height: `${heightPx}px` }}
                      className={`group absolute right-1 left-1 z-10 flex overflow-hidden rounded-lg border text-left shadow-xs transition ${style.cardBg} ${style.cardBorder}`}
                    >
                      <div className={`w-1 shrink-0 ${style.accentBar}`} />
                      <div className="flex min-w-0 flex-1 flex-col justify-between px-2 py-1">
                        <div>
                          <div className="flex items-center justify-between gap-1">
                            <span className="truncate text-xs font-semibold text-slate-900">
                              {ev.title}
                            </span>
                            <span
                              className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-bold uppercase ${style.badgeBg} ${style.badgeText}`}
                            >
                              {style.roleLabel}
                            </span>
                          </div>
                          <div className="truncate text-[10px] font-medium text-slate-600">
                            {formatTimeInTz(ev.start_time, timezone)} –{" "}
                            {formatTimeInTz(ev.end_time, timezone)}
                          </div>
                        </div>
                        {heightPx >= 48 && (
                          <div className="flex items-center justify-between gap-1 text-[10px] text-slate-500">
                            <span className="truncate">{ev.creator_name}</span>
                            <span className="rounded bg-white/80 px-1 py-0.2 text-[9px] font-semibold text-slate-600">
                              {sourceTag}
                            </span>
                          </div>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
