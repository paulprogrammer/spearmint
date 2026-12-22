import React, { useState } from "react";
import useTranslation from "~lib/i18n";
import { useRouter } from "~lib/router";
import { useUser } from "../../store/session";
import { useFlags } from "../../store/flags";
import { AttachmentPreview } from "./AttachmentPreview";
import { CommentComposer } from "./CommentComposer";
import { TicketActivity } from "./TicketActivity";
import { TicketHeader } from "./TicketHeader";
import { TicketQuickActions } from "./TicketQuickActions";
import { TicketSidebar } from "./TicketSidebar";
import type { PreviewAttachment } from "./types";
import { useTicketDetail } from "./useTicketDetail";

/**
 * Ticket details page. State and server calls live in useTicketDetail;
 * this component only wires them to the view components.
 */
export default function Ticket({ variant }: { variant?: "dashboard" | "portal" }) {
  const router = useRouter();
  const { t } = useTranslation("peppermint");
  const { user } = useUser();
  const { isEnabled, setFlag } = useFlags();
  const isPortal = variant === "portal";

  const id = router.query.id ? String(router.query.id) : undefined;
  const detail = useTicketDetail(id, user);
  const { ticket } = detail;
  const [preview, setPreview] = useState<PreviewAttachment | null>(null);

  if (detail.isLoading) {
    return (
      <div className="min-h-screen flex flex-col justify-center items-center py-12 sm:px-6 lg:px-8">
        <h2>Loading data ...</h2>
      </div>
    );
  }

  if (detail.isError || !ticket) {
    return (
      <div className="min-h-screen flex flex-col justify-center items-center py-12 sm:px-6 lg:px-8">
        <h2 className="text-2xl font-bold">Error fetching data ...</h2>
        {detail.error && <p className="mt-2 text-sm">{detail.error.message}</p>}
      </div>
    );
  }

  return (
    <div>
      <main className="flex-1 min-h-[90vh] py-8">
        <div className="mx-auto max-w-7xl w-full px-4 flex flex-col lg:flex-row justify-center">
          <div className="lg:border-r lg:pr-8 lg:w-2/3">
            <TicketHeader
              ticket={ticket}
              title={detail.title}
              setTitle={detail.setTitle}
              t={t}
              user={user}
              setPublic={detail.setPublic}
              onDelete={detail.deleteTicket}
            />
            {!isPortal && (
              <TicketQuickActions
                ticket={ticket}
                users={detail.users}
                onAssign={detail.assign}
                onPriority={detail.changePriority}
              />
            )}
            <TicketActivity
              ticket={ticket}
              files={detail.files}
              isPortal={isPortal}
              onPreview={setPreview}
            >
              <CommentComposer
                ticket={ticket}
                enterToSend={isEnabled("ticket_enter_to_send")}
                onEnterToSendChange={(v) => setFlag("ticket_enter_to_send", v)}
                onSend={detail.sendMessage}
                onToggleComplete={detail.toggleComplete}
                t={t}
              />
            </TicketActivity>
          </div>
          <TicketSidebar
            ticket={ticket}
            files={detail.files}
            isPortal={isPortal}
            isAdmin={Boolean(user?.isAdmin)}
            users={detail.users}
            businessUnits={detail.businessUnits}
            onAssign={detail.assign}
            onPriority={detail.changePriority}
            onBusinessUnit={detail.changeBusinessUnit}
            onDeleteFile={detail.deleteFile}
            t={t}
          />
        </div>
      </main>

      {preview && <AttachmentPreview previewAttachment={preview} onClose={() => setPreview(null)} />}
    </div>
  );
}
