"use client";

import {
  AlertTriangle,
  Calendar,
  ChevronLeft,
  ChevronRight,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
} from "lucide-react";
import { signIn, signOut } from "next-auth/react";
import { SUPPORTED_TIMEZONES } from "@/lib/dateUtils";
import type { AuthUserStatus } from "@/lib/types";

interface HeaderProps {
  currentLabel: string;
  viewMode: "week" | "day";
  onViewModeChange: (mode: "week" | "day") => void;
  onNavigate: (dir: -1 | 0 | 1) => void;
  timezone: string;
  onTimezoneChange: (tz: string) => void;
  isSyncing: boolean;
  lastSyncedAt: string | null;
  onManualRefresh: () => void;
  onNewEvent: () => void;
  onToggleConflicts: () => void;
  conflictCount: number;
  userEmail?: string | null;
  userName?: string | null;
  userStatuses: AuthUserStatus[];
}

export function Header({
  currentLabel,
  viewMode,
  onViewModeChange,
  onNavigate,
  timezone,
  onTimezoneChange,
  isSyncing,
  lastSyncedAt,
  onManualRefresh,
  onNewEvent,
  onToggleConflicts,
  conflictCount,
  userEmail,
  userName,
  userStatuses,
}: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Left: Brand & Date Navigation */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Calendar className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-slate-900">
                Shared Google Calendar
              </h1>
              <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
                <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                <span>
                  Live sync (4s)
                  {lastSyncedAt ? ` · Updated ${lastSyncedAt}` : ""}
                </span>
              </div>
            </div>
          </div>

          <div className="ml-2 flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1">
            <button
              type="button"
              onClick={() => onNavigate(-1)}
              className="rounded-md p-1.5 text-slate-600 hover:bg-white hover:text-slate-900 hover:shadow-xs"
              title="Previous"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => onNavigate(0)}
              className="rounded-md px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-white hover:text-slate-900 hover:shadow-xs"
            >
              Today
            </button>
            <button
              type="button"
              onClick={() => onNavigate(1)}
              className="rounded-md p-1.5 text-slate-600 hover:bg-white hover:text-slate-900 hover:shadow-xs"
              title="Next"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          <span className="text-sm font-semibold text-slate-800">{currentLabel}</span>
        </div>

        {/* Center/Right: Controls, User Legend & Auth */}
        <div className="flex flex-wrap items-center gap-2.5">
          {/* User A / B connection pills */}
          <div className="hidden items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 xl:flex">
            {userStatuses.length > 0 ? (
              userStatuses.map((u, idx) => (
                <div
                  key={u.email}
                  className="flex items-center gap-1.5 text-xs text-slate-700"
                  title={`${u.email} (${u.connected ? "Google Calendar authorized" : "Sign in once on web app to authorize"})`}
                >
                  <span
                    className={`h-2.5 w-2.5 rounded-full ${
                      idx === 0 ? "bg-indigo-600" : "bg-emerald-600"
                    }`}
                  />
                  <span className="font-medium">{u.role}</span>
                  <span
                    className={`rounded px-1 py-0.5 text-[10px] font-medium ${
                      u.connected
                        ? "bg-emerald-100 text-emerald-700"
                        : "bg-slate-200 text-slate-600"
                    }`}
                  >
                    {u.connected ? "Ready" : "Pending"}
                  </span>
                </div>
              ))
            ) : (
              <>
                <span className="flex items-center gap-1 text-xs font-medium text-indigo-700">
                  <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" /> User A
                </span>
                <span className="flex items-center gap-1 text-xs font-medium text-emerald-700">
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" /> User B
                </span>
              </>
            )}
          </div>

          {/* Timezone selector */}
          <select
            value={timezone}
            onChange={(e) => onTimezoneChange(e.target.value)}
            aria-label="Time zone"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 shadow-xs focus:border-indigo-500 focus:outline-none"
          >
            {SUPPORTED_TIMEZONES.map((tz) => (
              <option key={tz.value} value={tz.value}>
                {tz.label}
              </option>
            ))}
          </select>

          {/* Day / Week switcher */}
          <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            {(["week", "day"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => onViewModeChange(mode)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize transition ${
                  viewMode === mode
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>

          {/* Manual Refresh */}
          <button
            type="button"
            onClick={onManualRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50"
            title="Refresh events now"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isSyncing ? "animate-spin text-indigo-600" : ""}`} />
            <span className="hidden sm:inline">Refresh</span>
          </button>

          {/* Conflict Logs drawer toggle */}
          <button
            type="button"
            onClick={onToggleConflicts}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
            title="View conflict audit log"
          >
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
            <span className="hidden sm:inline">Conflicts</span>
            {conflictCount > 0 && (
              <span className="rounded-full bg-amber-200 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                {conflictCount}
              </span>
            )}
          </button>

          {/* New Event button */}
          <button
            type="button"
            onClick={onNewEvent}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Event</span>
          </button>

          {/* Google Sign-In / User Profile */}
          {userEmail ? (
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1">
              <div className="hidden text-right sm:block">
                <div className="text-xs font-semibold text-slate-800">
                  {userName || userEmail.split("@")[0]}
                </div>
                <div className="text-[10px] text-slate-500">{userEmail}</div>
              </div>
              <button
                type="button"
                onClick={() => signOut()}
                className="rounded-md p-1 text-slate-500 hover:bg-white hover:text-slate-900"
                title="Sign out"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => signIn("google")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 shadow-xs hover:bg-slate-50"
            >
              <LogIn className="h-3.5 w-3.5 text-indigo-600" />
              <span>Sign in with Google</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
