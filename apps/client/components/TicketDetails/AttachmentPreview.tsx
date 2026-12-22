import React from "react";
import { Download } from "lucide-react";
import type { PreviewAttachment } from "./types";

interface AttachmentPreviewProps {
  previewAttachment: PreviewAttachment;
  onClose: () => void;
}

export function AttachmentPreview({ previewAttachment, onClose }: AttachmentPreviewProps) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      onClick={() => onClose()}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="relative max-h-[90vh] max-w-[90vw]"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className="absolute -top-3 -right-3 h-10 w-10 rounded-full bg-background text-foreground shadow flex items-center justify-center"
          onClick={() => onClose()}
          aria-label="Close"
        >
          <span className="text-xl leading-none">×</span>
        </button>
        <div className="flex flex-col items-center gap-3">
          {previewAttachment.kind === "video" ? (
            <video
              src={previewAttachment.url}
              controls
              autoPlay
              playsInline
              className="max-h-[85vh] max-w-[90vw] rounded-md bg-black"
            />
          ) : (
            <img
              src={previewAttachment.url}
              alt={previewAttachment.filename || "image"}
              className="max-h-[85vh] max-w-[90vw] rounded-md"
            />
          )}

          <div className="flex items-center gap-2 text-xs text-white/90">
            <a
              href={previewAttachment.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-2 rounded-md bg-white/10 px-3 py-2 hover:bg-white/20"
            >
              <Download className="h-4 w-4" />
              <span>Download</span>
            </a>
            {typeof previewAttachment.size === "number" && (
              <span className="opacity-80">
                {Math.max(1, Math.round(previewAttachment.size / 1024))}{" "}
                KB
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
