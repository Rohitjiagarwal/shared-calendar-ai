"use client";

import { AlertTriangle, X } from "lucide-react";
import { formatTimeInTz } from "@/lib/dateUtils";
import type { ConflictLogEntry } from "@/lib/types";

interface ConflictLogDrawerProps {
  isOpen: boolean;
  logs: ConflictLogEntry[];
  timezone: string;
  onClose: () => void;
}

export function ConflictLogDrawer({
  isOpen,
  logs,
  timezone,
  onClose,
}: ConflictLogDrawerProps) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/35 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-md flex-col border-l border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Firestore Conflict Audit Log
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {logs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-6 text-center text-xs text-slate-500">
              No scheduling conflicts recorded yet. Overlapping attempts across users (via Web UI or Gemini MCP) will appear here in real time.
            </div>
          ) : (
            logs.map((log) => (
              <div
                key={log.id}
                className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/60 p-3.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">
                    {log.attempted_title}
                  </span>
                  <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                    {log.source}
                  </span>
                </div>
                <p className="text-slate-700">
                  <span className="font-semibold">{log.attempted_by_name}</span> tried{" "}
                  {formatTimeInTz(log.requested_start, timezone)} –{" "}
                  {formatTimeInTz(log.requested_end, timezone)}, which overlapped{" "}
                  <span className="font-semibold">{log.conflicting_with_title}</span> (
                  {log.conflicting_with_email}).
                </p>
                {log.suggested_alternatives?.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    {log.suggested_alternatives.slice(0, 3).map((alt) => (
                      <span
                        key={alt.start_time}
                        className="rounded-md border border-amber-200 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-700"
                      >
                        {alt.label}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
