export const SUPPORTED_TIMEZONES = [
  { value: "Asia/Kolkata", label: "IST (Asia/Kolkata)" },
  { value: "UTC", label: "UTC" },
  { value: "America/New_York", label: "EST/EDT (New York)" },
  { value: "Europe/London", label: "GMT/BST (London)" },
  { value: "Asia/Singapore", label: "SGT (Singapore)" },
];

export function getDateKeyInTz(isoStr: string, tz: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(isoStr)) return isoStr;
  const d = new Date(isoStr);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: tz,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${map.year}-${map.month}-${map.day}`;
}

export function getTimePartsInTz(
  isoStr: string,
  tz: string
): { hour: number; minute: number; totalMinutes: number } {
  if (/^\d{4}-\d{2}-\d{2}$/.test(isoStr)) {
    return { hour: 0, minute: 0, totalMinutes: 0 };
  }
  const d = new Date(isoStr);
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: tz,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(d);
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  const hour = Number(map.hour === "24" ? 0 : map.hour);
  const minute = Number(map.minute);
  return { hour, minute, totalMinutes: hour * 60 + minute };
}

export function formatTimeInTz(isoStr: string, tz: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(isoStr)) return "All day";
  const d = new Date(isoStr);
  return new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(d);
}

export function formatDateHeader(dateKey: string): { weekday: string; dayNum: string; full: string } {
  const [y, m, d] = dateKey.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d, 12, 0, 0));
  return {
    weekday: new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" }).format(dt),
    dayNum: String(d),
    full: new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC",
    }).format(dt),
  };
}

export function addDaysToDateKey(dateKey: string, deltaDays: number): string {
  const [y, m, d] = dateKey.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays, 12, 0, 0));
  return dt.toISOString().slice(0, 10);
}

export function getWeekDateKeys(anchorDateKey: string): string[] {
  const [y, m, d] = anchorDateKey.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d, 12, 0, 0));
  const dayOfWeek = dt.getUTCDay(); // 0=Sun..6=Sat
  const sunday = addDaysToDateKey(anchorDateKey, -dayOfWeek);
  return Array.from({ length: 7 }, (_, i) => addDaysToDateKey(sunday, i));
}

export function getOffsetStringForTz(dateKey: string, timeHHMM: string, tz: string): string {
  const [y, m, d] = dateKey.split("-").map(Number);
  const [hh, mm] = timeHHMM.split(":").map(Number);
  const probeUtc = new Date(Date.UTC(y, m - 1, d, hh, mm, 0));

  const tzParts = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    timeZoneName: "shortOffset",
  }).formatToParts(probeUtc);
  const offsetPart = tzParts.find((p) => p.type === "timeZoneName")?.value ?? "GMT";
  if (offsetPart === "GMT" || offsetPart === "UTC") return "+00:00";

  const match = offsetPart.match(/GMT([+-])(\d{1,2})(?::?(\d{2}))?/);
  if (!match) return "+00:00";
  const sign = match[1];
  const hours = match[2].padStart(2, "0");
  const mins = (match[3] ?? "00").padStart(2, "0");
  return `${sign}${hours}:${mins}`;
}

export function buildIsoInTz(dateKey: string, timeHHMM: string, tz: string): string {
  const offset = getOffsetStringForTz(dateKey, timeHHMM, tz);
  return `${dateKey}T${timeHHMM}:00${offset}`;
}

export function getUserVisualStyle(creatorEmail: string): {
  roleLabel: string;
  cardBg: string;
  cardBorder: string;
  accentBar: string;
  badgeBg: string;
  badgeText: string;
} {
  const userA = (process.env.NEXT_PUBLIC_USER_A_EMAIL || "rohitags2004@gmail.com").toLowerCase();
  const userB = (process.env.NEXT_PUBLIC_USER_B_EMAIL || "rohitag177@gmail.com").toLowerCase();
  const normalized = creatorEmail.toLowerCase();

  if (normalized === userA) {
    return {
      roleLabel: "User A",
      cardBg: "bg-indigo-50/95 hover:bg-indigo-100/95",
      cardBorder: "border-indigo-200",
      accentBar: "bg-indigo-600",
      badgeBg: "bg-indigo-100",
      badgeText: "text-indigo-700",
    };
  }
  if (normalized === userB) {
    return {
      roleLabel: "User B",
      cardBg: "bg-emerald-50/95 hover:bg-emerald-100/95",
      cardBorder: "border-emerald-200",
      accentBar: "bg-emerald-600",
      badgeBg: "bg-emerald-100",
      badgeText: "text-emerald-700",
    };
  }
  return {
    roleLabel: "Guest",
    cardBg: "bg-amber-50/95 hover:bg-amber-100/95",
    cardBorder: "border-amber-200",
    accentBar: "bg-amber-600",
    badgeBg: "bg-amber-100",
    badgeText: "text-amber-700",
  };
}
