import React from "react";
import { ClientCombo, IconCombo, UserCombo } from "../Combo";
import { AttachmentList } from "./AttachmentList";
import { priorityOptions } from "./constants";
import type { PickerOption, TicketDetail, TicketFile } from "./types";

interface TicketSidebarProps {
  ticket: TicketDetail;
  files: TicketFile[];
  isPortal: boolean;
  isAdmin: boolean;
  users: PickerOption[] | undefined;
  businessUnits: PickerOption[] | undefined;
  onAssign: (user: PickerOption | null) => void;
  onPriority: (option: PickerOption) => void;
  onBusinessUnit: (option: PickerOption | null) => void;
  onDeleteFile: (file: TicketFile) => void;
  t: (key: string) => string;
}

function businessUnitLabel(ticket: TicketDetail): string {
  if (ticket.businessUnit) {
    const client = ticket.client?.name ? `${ticket.client.name} / ` : "";
    return `${client}${ticket.businessUnit.name}`;
  }
  return ticket.client?.name ?? "No Business Unit Assigned";
}

export function TicketSidebar({
  ticket,
  files,
  isPortal,
  isAdmin,
  users,
  businessUnits,
  onAssign,
  onPriority,
  onBusinessUnit,
  onDeleteFile,
  t,
}: TicketSidebarProps) {
  return (
    <div
      className={`hidden lg:block lg:pl-8 lg:order-2 order-1 ${
        isPortal ? "opacity-60 pointer-events-none" : ""
      }`}
    >
      <h2 className="sr-only">{t("details")}</h2>
      <div className="space-y-1 py-2">
        <AttachmentList files={files} canDelete={isAdmin} onDelete={onDeleteFile} />
        {users && (
          <UserCombo
            value={users}
            update={onAssign}
            defaultName={ticket.assignedTo?.name ?? ""}
            showIcon={true}
            placeholder="Change User..."
            hideInitial={false}
          />
        )}
        <IconCombo
          value={priorityOptions}
          update={onPriority}
          defaultName={ticket.priority ?? ""}
          hideInitial={false}
        />
        {businessUnits && (
          <ClientCombo
            value={businessUnits}
            update={onBusinessUnit}
            defaultName={businessUnitLabel(ticket)}
            showIcon={true}
            hideInitial={false}
          />
        )}
      </div>
    </div>
  );
}
