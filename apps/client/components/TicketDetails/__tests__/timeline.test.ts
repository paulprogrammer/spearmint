import { describe, expect, it } from "vitest";
import { bubbleStyle, buildTimeline, isAttachmentOnlyComment } from "../timeline";
import type { TicketComment, TicketFile } from "../types";

const staff = { id: "u-staff", name: "Alice Staff", external_user: false };
const client = { id: "u-client", name: "Bob Client", external_user: true };

describe("timeline", () => {
  it("identifies legacy attachment-only comments", () => {
    expect(isAttachmentOnlyComment("![img](/api/v1/storage/ticket-file/123)")).toBe(true);
    expect(isAttachmentOnlyComment("[doc.pdf](/api/v1/storage/ticket-file/456)")).toBe(true);
    expect(isAttachmentOnlyComment("See attached ![img](/api/v1/storage/ticket-file/123)")).toBe(false);
    expect(isAttachmentOnlyComment("")).toBe(false);
  });

  it("groups files uploaded within 15s by the same user into the comment bubble", () => {
    const comments: TicketComment[] = [
      { id: "c1", text: "Here is the screenshot", createdAt: "2026-01-01T10:00:00Z", user: staff },
      { id: "c-legacy", text: "![old](/api/v1/storage/ticket-file/9)", createdAt: "2026-01-01T10:00:02Z", user: staff },
    ];
    const files: TicketFile[] = [
      { id: "f1", filename: "shot.png", createdAt: "2026-01-01T10:00:05Z", user: staff, url: "/dl/f1" },
      { id: "f2", filename: "later.png", createdAt: "2026-01-01T10:01:00Z", user: staff, url: "/dl/f2" },
      { id: "f3", filename: "other.png", createdAt: "2026-01-01T10:00:03Z", user: client, url: "/dl/f3" },
    ];

    const timeline = buildTimeline(comments, files);
    expect(timeline).toHaveLength(3);

    expect(timeline[0].kind).toBe("comment");
    if (timeline[0].kind === "comment") {
      expect(timeline[0].id).toBe("c1");
      expect(timeline[0].attachments.map((a) => a.id)).toEqual(["f1"]);
    }
    expect(timeline[1]).toMatchObject({ kind: "file", id: "f3" });
    expect(timeline[2]).toMatchObject({ kind: "file", id: "f2" });
  });

  it("aligns staff right on dashboard and client right on portal", () => {
    const staffEntry = { kind: "comment" as const, id: "1", createdAt: "2026-01-01T00:00:00Z", user: staff, text: "hi", attachments: [] };
    const clientEntry = { kind: "comment" as const, id: "2", createdAt: "2026-01-01T00:00:00Z", user: client, text: "hi", attachments: [] };

    expect(bubbleStyle(staffEntry, false).alignClass).toBe("justify-end");
    expect(bubbleStyle(clientEntry, false).alignClass).toBe("justify-start");
    expect(bubbleStyle(staffEntry, true).alignClass).toBe("justify-start");
    expect(bubbleStyle(clientEntry, true).alignClass).toBe("justify-end");
  });

  it("falls back through name -> email -> replyEmail -> Unknown", () => {
    const entry = {
      kind: "comment" as const,
      id: "1",
      createdAt: "2026-01-01T00:00:00Z",
      user: null,
      replyEmail: "caller@example.com",
      text: "hello",
      attachments: [],
    };
    expect(bubbleStyle(entry, false).name).toBe("caller@example.com");
    expect(bubbleStyle({ ...entry, replyEmail: undefined }, false).name).toBe("Unknown");
  });
});
