import React, { useEffect, useRef } from "react";
import type { PreviewAttachment, TicketDetail, TicketFile } from "./types";
import moment from "moment";
import { Avatar, AvatarFallback, AvatarImage } from "@/shadcn/ui/avatar";
import { Download, Play } from "lucide-react";
import { renderInlineMarkdown } from "./utils";
import { buildTimeline, bubbleStyle } from "./timeline";

interface MessageListProps {
  ticket: TicketDetail;
  files: TicketFile[];
  isPortal: boolean;
  onPreview: (attachment: PreviewAttachment) => void;
}

export function MessageList({ ticket, files, isPortal, onPreview }: MessageListProps) {
  const timeline = buildTimeline(ticket?.comments, files);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  // Keep the newest message in view.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [timeline.length]);

  return (
      <div
        className="space-y-3 max-h-[60vh] overflow-y-auto pr-1"
        ref={scrollRef}
      >
        <ul role="list" className="space-y-3">
        {timeline.map((item) => {
          const { alignClass, bubbleClass, name, avatarUrl, avatarFallback } =
            bubbleStyle(item, isPortal);

            return (
              <li key={`${item.kind}-${item.id}`}>
                <div className={`flex ${alignClass}`}>
                  <div className="flex items-end gap-2 max-w-[85%]">
                    {alignClass === "justify-start" && (
                      <Avatar className="w-6 h-6 shrink-0">
                        <AvatarImage src={avatarUrl} />
                        <AvatarFallback>
                          {avatarFallback}
                        </AvatarFallback>
                      </Avatar>
                    )}

                    <div
                      className={`group relative rounded-2xl px-4 py-2 text-sm shadow-sm ${bubbleClass}`}
                    >
                      <div className="flex items-center gap-2 mb-1 opacity-80">
                        <span className="text-xs font-medium">
                          {name}
                        </span>
                        <span className="text-[11px]">
                          {moment(item.createdAt).format(
                            "LLL"
                          )}
                        </span>
                      </div>

                      {item.kind === "comment" ? (
                        <>
                          <div
                            className="leading-relaxed"
                            dangerouslySetInnerHTML={{
                              __html: renderInlineMarkdown(
                                String(item.text || "")
                              ),
                            }}
                          />
                          {Array.isArray(item.attachments) &&
                            item.attachments.length > 0 && (
                              <div className="mt-3 space-y-2">
                                {item.attachments.map((att: any) => (
                                  <div
                                    key={att.id}
                                    className="flex items-center gap-3"
                                  >
                                    {typeof att.mime === "string" &&
                                    att.mime.startsWith("image/") ? (
                                      <button
                                        type="button"
                                        className="shrink-0"
                                        onClick={() =>
                                          onPreview({
                                            url: att.url,
                                            filename: att.filename,
                                            mime: att.mime,
                                            size: att.size,
                                            kind: "image",
                                          })
                                        }
                                      >
                                        <img
                                          src={att.url}
                                          alt="image attachment"
                                          className="max-w-[200px] h-auto rounded-md border border-border/60 object-contain cursor-zoom-in"
                                        />
                                      </button>
                                    ) : typeof att.mime === "string" &&
                                      att.mime.startsWith("video/") ? (
                                      <div className="flex flex-col items-start gap-1">
                                        <button
                                          type="button"
                                          className="shrink-0"
                                          onClick={() =>
                                            onPreview({
                                              url: att.url,
                                              filename: att.filename,
                                              mime: att.mime,
                                              size: att.size,
                                              kind: "video",
                                            })
                                          }
                                        >
                                          <div className="relative inline-block">
                                            <video
                                              src={att.url}
                                              muted
                                              playsInline
                                              preload="metadata"
                                              className="max-w-[200px] h-auto rounded-md border border-border/60 cursor-pointer"
                                            />
                                            <div className="absolute inset-0 flex items-center justify-center">
                                              <div className="flex h-14 w-14 items-center justify-center rounded-full bg-white/80 shadow-md">
                                                <Play className="h-7 w-7 text-gray-600" />
                                              </div>
                                            </div>
                                          </div>
                                        </button>
                                        {att.filename && (
                                          <div className="max-w-[200px] truncate text-xs font-medium opacity-90">
                                            {att.filename}
                                          </div>
                                        )}
                                      </div>
                                    ) : (
                                      <>
                                        <div className="h-16 w-16 rounded-md border border-border/60 bg-background/50 flex items-center justify-center text-[10px] text-muted-foreground shrink-0">
                                          FILE
                                        </div>
                                        <div className="min-w-0">
                                          <div className="truncate font-medium text-xs">
                                            {att.filename}
                                          </div>
                                          <div className="mt-1 flex items-center gap-2">
                                            <a
                                              href={att.url}
                                              target="_blank"
                                              rel="noreferrer"
                                              className="inline-flex items-center justify-center rounded-md p-1 hover:bg-accent/40"
                                              aria-label="Download"
                                              title="Download"
                                            >
                                              <Download className="h-4 w-4" />
                                            </a>
                                            {typeof att.size ===
                                              "number" && (
                                              <span className="text-[11px] opacity-80">
                                                {Math.max(
                                                  1,
                                                  Math.round(
                                                    att.size /
                                                      1024
                                                  )
                                                )}{" "}
                                                KB
                                              </span>
                                            )}
                                          </div>
                                        </div>
                                      </>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                        </>
                      ) : (
                        <div className="flex items-center gap-3">
                          {typeof item.mime === "string" &&
                          item.mime.startsWith("image/") ? (
    <div className="flex flex-col items-start gap-1">
      <button
        type="button"
        className="shrink-0"
        onClick={() =>
          onPreview({
            url: item.url,
            filename: item.filename,
            mime: item.mime,
            size: item.size,
            kind: "image",
          })
        }
      >
        <img
          src={item.url}
          alt="image attachment"
          className="max-w-[200px] h-auto rounded-md border border-border/60 object-contain cursor-zoom-in"
        />
      </button>
    </div>
                          ) : (
                            <>
                              {typeof item.mime === "string" &&
                              item.mime.startsWith("video/") ? (
                                <div className="flex flex-col items-start gap-1">
                                  <button
                                    type="button"
                                    className="shrink-0"
                                    onClick={() =>
                                      onPreview({
                                        url: item.url,
                                        filename: item.filename,
                                        mime: item.mime,
                                        size: item.size,
                                        kind: "video",
                                      })
                                    }
                                  >
                                    <div className="relative inline-block">
                                      <video
                                        src={item.url}
                                        muted
                                        playsInline
                                        preload="metadata"
                                        className="max-w-[200px] h-auto rounded-md border border-border/60 cursor-pointer"
                                      />
                                      <div className="absolute inset-0 flex items-center justify-center">
                                        <div className="flex h-14 w-14 items-center justify-center rounded-full bg-white/80 shadow-md">
                                          <Play className="h-7 w-7 text-gray-600" />
                                        </div>
                                      </div>
                                    </div>
                                  </button>
                                  {item.filename && (
                                    <div className="max-w-[200px] truncate text-xs font-medium opacity-90">
                                      {item.filename}
                                    </div>
                                  )}
                                </div>
                              ) : (
                                <>
                                  <div className="h-16 w-16 rounded-md border border-border/60 bg-background/50 flex items-center justify-center text-[10px] text-muted-foreground shrink-0">
                                    FILE
                                  </div>
                                  <div className="min-w-0">
                                    <div className="truncate font-medium text-xs">
                                      {item.filename}
                                    </div>
                                    <div className="mt-1 flex items-center gap-2">
                                      <a
                                        href={item.url}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="inline-flex items-center justify-center rounded-md p-1 hover:bg-accent/40"
                                        aria-label="Download"
                                        title="Download"
                                      >
                                        <Download className="h-4 w-4" />
                                      </a>
                                      {typeof item.size ===
                                        "number" && (
                                        <span className="text-[11px] opacity-80">
                                          {Math.max(
                                            1,
                                            Math.round(
                                              item.size / 1024
                                            )
                                          )}{" "}
                                          KB
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                </>
                              )}
                            </>
                          )}
                        </div>
                      )}
                    </div>

                    {alignClass === "justify-end" && (
                      <Avatar className="w-6 h-6 shrink-0">
                        <AvatarImage src={avatarUrl} />
                        <AvatarFallback>
                          {avatarFallback}
                        </AvatarFallback>
                      </Avatar>
                    )}
                  </div>
                </div>
              </li>
            );
        })}
        </ul>
      </div>
  );
}
