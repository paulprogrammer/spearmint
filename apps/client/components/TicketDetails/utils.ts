import type { components } from "@spearmint/contracts/v2";
import { ApiError } from "~lib/v2-api";
import type { PickerOption } from "./types";

export type TicketPriority = components["schemas"]["TicketPriority"];

export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;

/** The API calls "medium" priority "normal". */
export function toApiPriority(priority: string): TicketPriority {
  const p = priority.toLowerCase();
  if (p === "low" || p === "high") return p;
  return "normal";
}

/** "Client / Business Unit" picker options for active business units only. */
export function buildBusinessUnitOptions(clients: any[] | undefined | null): PickerOption[] {
  if (!Array.isArray(clients)) return [];
  return clients.flatMap((c) =>
    (c.businessUnits || [])
      .filter((bu: any) => bu.active !== false)
      .map((bu: any) => ({ id: bu.id, name: `${c.name} / ${bu.name}` }))
  );
}

/** Message to show for a failed call: the server's problem detail when there is one. */
export function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  return fallback;
}

export interface AttachmentCheck {
  accepted: File[];
  rejected: { file: File; reason: string }[];
}

/** Non-video files over 10 MB are rejected; videos are exempt. */
export function checkAttachments(files: File[], maxBytes = MAX_ATTACHMENT_BYTES): AttachmentCheck {
  const accepted: File[] = [];
  const rejected: { file: File; reason: string }[] = [];
  for (const file of files) {
    const isVideo = typeof file.type === "string" && file.type.startsWith("video/");
    if (!isVideo && file.size > maxBytes) {
      const mb = (file.size / (1024 * 1024)).toFixed(1);
      rejected.push({
        file,
        reason: `"${file.name}" is ${mb} MB. Maximum file size is ${maxBytes / (1024 * 1024)} MB.`,
      });
    } else {
      accepted.push(file);
    }
  }
  return { accepted, rejected };
}

export function renderInlineMarkdown(input: string) {
  const escaped = input
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");

  // Render markdown images: ![alt](url)
  const withImages = escaped.replace(
    /!\[([^\]]*)\]\(([^)]+)\)/g,
    (_m, alt, url) => {
      const safeUrl = String(url).trim();
      if (!safeUrl.startsWith("/api/v2/storage/files/")) {
        return _m;
      }
      const safeAlt = String(alt || "");
      return `<img src="${safeUrl}" alt="${safeAlt}" class="max-w-full rounded-md border border-border/60 my-2" />`;
    }
  );

  // Render markdown links: [text](url) — allow any URL, not just storage
  const withMdLinks = withImages.replace(
    /\[([^\]]+)\]\(([^)]+)\)/g,
    (_m, text, url) => {
      const safeUrl = String(url).trim();
      const safeText = String(text || "link");
      return `<a href="${safeUrl}" target="_blank" rel="noreferrer noopener" class="underline text-sky-600 dark:text-sky-400 hover:text-sky-500">${safeText}</a>`;
    }
  );

  // Convert newlines to <br> first, then process bare URLs
  const withBreaks = withMdLinks.replace(/\n/g, "<br />");

  // Embed YouTube videos (must run before generic URL linkification)
  const withYoutube = withBreaks.replace(
    /(?:https?:\/\/)?(?:www\.)?(?:youtube\.com\/watch\?v=|youtu\.be\/)([\w-]{11})(?:[^\s<]*)/g,
    (_m, videoId) => {
      return `<div class="my-2"><iframe src="https://www.youtube.com/embed/${videoId}" class="w-full max-w-[480px] aspect-video rounded-lg border border-border/60" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe></div>`;
    }
  );

  // Linkify remaining bare URLs that aren't already inside an href or src
  const withAutoLinks = withYoutube.replace(
    /(?<!href="|src="|href=&#039;|src=&#039;)(https?:\/\/[^\s<>"']+)/g,
    (url) => {
      let display = url;
      try {
        const parsed = new URL(url);
        display =
          parsed.hostname +
          (parsed.pathname !== "/" ? parsed.pathname : "") +
          parsed.search;
        if (display.length > 60) display = display.slice(0, 57) + "...";
      } catch {}
      return `<a href="${url}" target="_blank" rel="noreferrer noopener" class="underline text-sky-600 dark:text-sky-400 hover:text-sky-500">${display}</a>`;
    }
  );

  return withAutoLinks;
}
