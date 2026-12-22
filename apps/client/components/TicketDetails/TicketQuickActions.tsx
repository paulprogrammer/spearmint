import React from "react";
import { IconCombo, UserCombo } from "../Combo";
import { priorityOptions } from "./constants";
import type { PickerOption, TicketDetail } from "./types";

interface TicketQuickActionsProps {
  ticket: TicketDetail;
  users: PickerOption[] | undefined;
  onAssign: (user: PickerOption | null) => void;
  onPriority: (option: PickerOption) => void;
}

/** Compact assignee/priority pickers shown below the header on small screens. */
export function TicketQuickActions({ ticket, users, onAssign, onPriority }: TicketQuickActionsProps) {
  return (
    <aside className="mt-4 lg:hidden">
      <div className="border-b pb-1">
        <div className="border-t pt-1">
          <div className="flex flex-col sm:flex-row space-x-2">
            <div className="ml-2">
              {users && (
                <UserCombo
                  value={users}
                  update={onAssign}
                  defaultName={ticket.assignedTo?.name ?? ""}
                  placeholder="Assign User..."
                  hideInitial={false}
                  showIcon={true}
                />
              )}
            </div>
            <IconCombo
              value={priorityOptions}
              update={onPriority}
              defaultName={ticket.priority ?? ""}
              hideInitial={false}
            />
          </div>
        </div>
      </div>
    </aside>
  );
}
