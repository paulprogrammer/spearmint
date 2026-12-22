import React from "react";
import { Trash2 } from "lucide-react";
import type { TicketFile } from "./types";

interface AttachmentListProps {
  files: TicketFile[];
  canDelete: boolean;
  onDelete: (file: TicketFile) => void;
}

export function AttachmentList({ files, canDelete, onDelete }: AttachmentListProps) {
  if (files.length === 0) return null;
  return (
    <div className="rounded-md border border-border/60 bg-secondary/20 p-3">
      <div className="text-sm font-semibold mb-2">Attachments</div>
      <div className="flex flex-col gap-2">
        {files.map((f) => (
          <div key={f.id} className="flex items-center justify-between gap-2 text-sm">
            <a href={f.url} target="_blank" rel="noreferrer" className="underline break-all">
              {f.filename}
            </a>
            {canDelete && (
              <button
                type="button"
                className="inline-flex items-center justify-center rounded-md p-1 hover:bg-accent/40"
                title="Delete attachment"
                onClick={() => onDelete(f)}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
