import { describe, expect, it } from "vitest";
import { formatDate, formatDateTime, formatRelative, formatTime } from "../dates";

describe("dates", () => {
  it("formats DD/MM/YYYY and handles invalid/empty inputs", () => {
    expect(formatDate(new Date(2026, 0, 5))).toBe("05/01/2026");
    expect(formatDate(null)).toBe("");
    expect(formatDate("not-a-date")).toBe("");
  });

  it("formats date-time and time strings", () => {
    const sample = new Date(2026, 5, 15, 14, 5, 9);
    expect(formatDateTime(sample)).toContain("2026");
    expect(formatTime(sample)).toContain("05:09");
  });

  it("formats relative times across units", () => {
    const now = Date.UTC(2026, 11, 22, 12, 0, 0);
    expect(formatRelative(now - 30_000, now)).toMatch(/30 seconds ago/i);
    expect(formatRelative(now - 5 * 60_000, now)).toMatch(/5 minutes ago/i);
    expect(formatRelative(now - 3 * 3600_000, now)).toMatch(/3 hours ago/i);
    expect(formatRelative(now - 2 * 86400_000, now)).toMatch(/2 days ago/i);
  });
});
