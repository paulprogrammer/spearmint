/** Lightweight native Intl date formatting helpers (replaces moment). */

type DateInput = string | number | Date | null | undefined;

function toDate(value: DateInput): Date | null {
  if (value === null || value === undefined || value === "") return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
  dateStyle: "long",
  timeStyle: "short",
});

const timeFmt = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: true,
});

const relFmt = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

/** DD/MM/YYYY */
export function formatDate(value: DateInput): string {
  const d = toDate(value);
  if (!d) return "";
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getFullYear()}`;
}

/** Long date + short time (equivalent to moment "LLL"). */
export function formatDateTime(value: DateInput): string {
  const d = toDate(value);
  return d ? dateTimeFmt.format(d) : "";
}

/** hh:mm:ss */
export function formatTime(value: DateInput): string {
  const d = toDate(value);
  return d ? timeFmt.format(d) : "";
}

/** Relative time string (equivalent to moment().fromNow()). */
export function formatRelative(value: DateInput, nowMs = Date.now()): string {
  const d = toDate(value);
  if (!d) return "";
  const diffSec = Math.round((d.getTime() - nowMs) / 1000);
  const abs = Math.abs(diffSec);
  if (abs < 60) return relFmt.format(diffSec, "second");
  const diffMin = Math.round(diffSec / 60);
  if (Math.abs(diffMin) < 60) return relFmt.format(diffMin, "minute");
  const diffHr = Math.round(diffMin / 60);
  if (Math.abs(diffHr) < 24) return relFmt.format(diffHr, "hour");
  const diffDay = Math.round(diffHr / 24);
  if (Math.abs(diffDay) < 30) return relFmt.format(diffDay, "day");
  const diffMonth = Math.round(diffDay / 30);
  if (Math.abs(diffMonth) < 12) return relFmt.format(diffMonth, "month");
  return relFmt.format(Math.round(diffDay / 365), "year");
}
