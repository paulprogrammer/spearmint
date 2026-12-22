import React, { useRef, useState } from "react";
import { CheckCircleIcon } from "@heroicons/react/20/solid";
import { LoaderCircle, Paperclip, Play } from "lucide-react";
import { Button } from "@/shadcn/ui/button";
import { Switch } from "@/shadcn/ui/switch";
import { usePendingFiles } from "./usePendingFiles";
import type { SendResult } from "./useTicketDetail";
import type { TicketDetail } from "./types";

interface CommentComposerProps {
  ticket: TicketDetail;
  enterToSend: boolean;
  onEnterToSendChange: (value: boolean) => void;
  /** Posts the text first, then uploads files. */
  onSend: (text: string, files: File[]) => Promise<SendResult>;
  onToggleComplete: () => void;
  t: (key: string) => string;
}

export function CommentComposer({
  ticket,
  enterToSend,
  onEnterToSendChange,
  onSend,
  onToggleComplete,
  t,
}: CommentComposerProps) {
  const [comment, setComment] = useState("");
  const [sending, setSending] = useState(false);
  const pending = usePendingFiles();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const canSend = Boolean(comment.trim()) || pending.files.length > 0;

  async function send() {
    if (!canSend || sending) return;
    setSending(true);
    try {
      const result = await onSend(comment, pending.files);
      if (result.commentSent) setComment("");
      pending.replace(result.failedFiles);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="mt-6">
      <div className="flex space-x-3">
        <div className="min-w-0 flex-1">
          <label htmlFor="message" className="sr-only">
            Message
          </label>

          {pending.previews.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-2">
              {pending.previews.map((p) => {
                const isImg = p.type.startsWith("image/");
                const isVid = p.type.startsWith("video/");
                return (
                  <div
                    key={p.url}
                    className="relative flex items-center gap-2 rounded-lg border border-border/60 bg-background/70 p-2"
                  >
                    {isImg ? (
                      <img src={p.url} alt={p.name} className="h-12 w-12 rounded object-cover" />
                    ) : isVid ? (
                      <div className="relative h-12 w-16 overflow-hidden rounded bg-black">
                        <video src={p.url} muted playsInline className="h-full w-full object-cover opacity-90" />
                        <div className="absolute inset-0 flex items-center justify-center">
                          <div className="flex h-7 w-7 items-center justify-center rounded-full bg-white/80">
                            <Play className="h-4 w-4 text-gray-700" />
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="h-12 w-12 rounded bg-muted/50 flex items-center justify-center text-[10px] text-muted-foreground">
                        FILE
                      </div>
                    )}
                    {!isImg && (
                      <div className="max-w-[180px]">
                        <div className="truncate text-xs font-medium">{p.name}</div>
                      </div>
                    )}
                    <button
                      type="button"
                      className="absolute -top-2 -right-2 inline-flex h-6 w-6 items-center justify-center rounded-full bg-background shadow border border-border/60 hover:bg-accent/50"
                      onClick={() => pending.remove(p.file)}
                      aria-label="Remove attachment"
                    >
                      <span className="text-sm leading-none">×</span>
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          <textarea
            id="message"
            name="message"
            rows={3}
            className="block w-full bg-secondary/50 dark:bg-secondary/50 rounded-md border-0 py-1.5 shadow-sm ring-1 ring-inset ring-background focus:ring-0 focus:ring-inset focus:ring-gray-900 sm:text-sm sm:leading-6"
            placeholder="Write a message"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            onKeyDown={(e) => {
              if (enterToSend && e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              pending.add(Array.from(e.dataTransfer?.files || []));
            }}
          />

          <div className="mt-4 flex items-center justify-end">
            <div className="flex flex-row items-center space-x-2 text-xs text-muted-foreground">
              <Switch
                checked={enterToSend}
                onCheckedChange={(value) => onEnterToSendChange(Boolean(value))}
              />
              <span>Enter to send</span>
            </div>
          </div>

          <div className="mt-4 flex items-center justify-between space-x-4">
            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                multiple
                disabled={sending}
                onChange={(e) => {
                  pending.add(Array.from(e.target.files || []));
                  e.target.value = "";
                }}
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
                disabled={sending}
                className="gap-2"
              >
                {sending ? (
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                ) : (
                  <Paperclip className="h-4 w-4" />
                )}
                Add files
              </Button>
              <span className="text-[11px] text-muted-foreground">Max 10 MB per file</span>
            </div>

            <div className="flex items-center justify-end space-x-4">
              <button
                type="button"
                onClick={onToggleComplete}
                className="inline-flex justify-center items-center gap-x-1.5 rounded-md bg-white hover:bg-gray-50 px-3 py-1.5 text-sm font-semibold text-gray-900 shadow-sm ring-1 ring-inset ring-gray-300"
              >
                <CheckCircleIcon
                  className={`-ml-0.5 h-5 w-5 ${ticket.isComplete ? "text-red-500" : "text-green-500"}`}
                  aria-hidden="true"
                />
                {ticket.isComplete ? t("reopen_issue") : t("close_issue")}
              </button>
              <button
                type="submit"
                onClick={send}
                disabled={!canSend || sending}
                className="inline-flex items-center justify-center rounded-md px-4 py-1.5 text-sm font-semibold text-white shadow-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-gray-900 bg-gray-900 hover:bg-gray-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                Send
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
