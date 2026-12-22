import type { TicketComment, TicketFile, TicketUser } from "./types";

/** Files uploaded within this window of a comment, by the same user, join its bubble. */
export const ATTACHMENT_GROUP_WINDOW_MS = 15_000;

const ATTACHMENT_ONLY =
  /^(\s*(?:!\[[^\]]*\]\(\/api\/v1\/storage\/ticket-file\/[^)]+\)|\[[^\]]+\]\(\/api\/v1\/storage\/ticket-file\/[^)]+\))\s*(?:\n+|$))+$/m;

/** Legacy comments that only contain an attachment link duplicate the file entry. */
export function isAttachmentOnlyComment(text: unknown): boolean {
  const s = String(text || "").trim();
  return s ? ATTACHMENT_ONLY.test(s) : false;
}

export interface CommentEntry {
  kind: "comment";
  id: string;
  createdAt: string;
  user?: TicketUser | null;
  text: string;
  replyEmail?: string;
  attachments: TicketFile[];
}

export interface FileEntry {
  kind: "file";
  id: string;
  createdAt: string;
  user?: TicketUser | null;
  filename: string;
  mime?: string;
  size?: number;
  url: string;
}

export type TimelineEntry = CommentEntry | FileEntry;

const time = (iso: string) => new Date(iso).getTime();

/** Merge comments and files into one chronological stream, grouping nearby files into comments. */
export function buildTimeline(
  comments: TicketComment[] | undefined,
  files: TicketFile[] | undefined
): TimelineEntry[] {
  const commentList = Array.isArray(comments) ? comments : [];
  const fileList = Array.isArray(files) ? files : [];

  const commentEntries: CommentEntry[] = commentList
    .filter((c) => !isAttachmentOnlyComment(c?.text))
    .map((c) => ({
      kind: "comment" as const,
      id: c.id,
      createdAt: c.createdAt,
      user: c.user,
      text: c.text || "",
      replyEmail: c.replyEmail,
      attachments: [],
    }))
    .sort((a, b) => time(a.createdAt) - time(b.createdAt));

  const fileEntries: FileEntry[] = fileList
    .map((f) => ({
      kind: "file" as const,
      id: f.id,
      createdAt: f.createdAt,
      user: f.user,
      filename: f.filename,
      mime: f.mime,
      size: f.size,
      url: f.url,
    }))
    .sort((a, b) => time(a.createdAt) - time(b.createdAt));

  const used = new Set<string>();
  for (const c of commentEntries) {
    const uid = c.user?.id;
    if (!uid) continue;
    const t = time(c.createdAt);
    c.attachments = fileEntries
      .filter(
        (f) =>
          !used.has(f.id) &&
          f.user?.id === uid &&
          Math.abs(time(f.createdAt) - t) <= ATTACHMENT_GROUP_WINDOW_MS
      )
      .map((f) => {
        used.add(f.id);
        return f as unknown as TicketFile;
      });
  }

  return [...commentEntries, ...fileEntries.filter((f) => !used.has(f.id))].sort(
    (a, b) => time(a.createdAt) - time(b.createdAt)
  );
}

export interface BubbleStyle {
  isSupport: boolean;
  alignClass: "justify-start" | "justify-end";
  bubbleClass: string;
  name: string;
  avatarUrl: string;
  avatarFallback: string;
}

/**
 * Messenger layout. Staff users are "support"; external users and email
 * senders are "client". Dashboard: support right. Portal: client right.
 */
export function bubbleStyle(entry: TimelineEntry, isPortal: boolean): BubbleStyle {
  const isSupport = Boolean(entry.user) && entry.user!.external_user !== true;
  const isClient = !isSupport;
  const alignRight = isPortal ? isClient : isSupport;
  const name =
    (typeof entry.user?.name === "string" ? entry.user.name.trim() : "") ||
    (typeof entry.user?.email === "string" ? entry.user.email : "") ||
    (entry.kind === "comment" ? entry.replyEmail : "") ||
    "Unknown";
  return {
    isSupport,
    alignClass: alignRight ? "justify-end" : "justify-start",
    bubbleClass: isSupport ? "bg-muted text-foreground" : "bg-teal-500 text-white",
    name,
    avatarUrl: entry.user?.image || "",
    avatarFallback: name.slice(0, 1),
  };
}
