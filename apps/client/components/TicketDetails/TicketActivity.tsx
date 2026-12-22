import React from "react";
import moment from "moment";
import TicketDetailContent from "../TicketDetailContent";
import { MessageList } from "./MessageList";
import type { PreviewAttachment, TicketDetail, TicketFile } from "./types";

interface TicketActivityProps {
  ticket: TicketDetail;
  files: TicketFile[];
  isPortal: boolean;
  onPreview: (attachment: PreviewAttachment) => void;
  /** The comment composer. */
  children: React.ReactNode;
}

export function TicketActivity({
  ticket,
  files,
  isPortal,
  onPreview,
  children,
}: TicketActivityProps) {
  return (
    <section aria-labelledby="activity-title" className="border-t mt-4">
      <div className="p-2 flex flex-col space-y-1">
        <span id="activity-title" className="sr-only">
          Activity
        </span>

        <div className="flex flex-row items-center text-sm space-x-1">
          {ticket.createdBy ? (
            <div className="flex flex-row space-x-1">
              <span>
                Created by
                <strong className="ml-1">{ticket.createdBy.name}</strong> at{" "}
              </span>
              <span>{moment(ticket.createdAt).format("LLL")}</span>
              {ticket.client?.name && (
                <span>
                  for <strong>{ticket.client.name}</strong>
                </span>
              )}
            </div>
          ) : (
            <div className="flex flex-row space-x-1">
              <span>Created at </span>
              <strong>{moment(ticket.createdAt).format("LLL")}</strong>
              {ticket.client?.name && (
                <span>
                  for <strong>{ticket.client.name}</strong>
                </span>
              )}
            </div>
          )}
        </div>

        {ticket.detail && (
          <div className="mb-3 rounded-xl border border-border/60 bg-card/70 px-4 py-3 shadow-sm">
            <div className="flex items-center gap-2 mb-1 text-xs text-muted-foreground">
              <span className="font-medium">{ticket.createdBy?.name || "Unknown"}</span>
              <span>•</span>
              <span>{moment(ticket.createdAt).format("LLL")}</span>
              <span className="ml-auto text-[10px] uppercase tracking-wider opacity-60">
                Original message
              </span>
            </div>
            <div className="text-sm leading-relaxed">
              <TicketDetailContent
                detail={ticket.detail}
                fromImap={false}
                className="bg-transparent p-0"
              />
            </div>
          </div>
        )}

        <MessageList
          ticket={ticket}
          files={files}
          isPortal={isPortal}
          onPreview={onPreview}
        />
        {children}
      </div>
    </section>
  );
}
