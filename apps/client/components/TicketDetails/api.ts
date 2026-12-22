/**
 * Ticket-details HTTP calls. Pure functions over v2Fetch/v2Json: every non-2xx
 * rejects with ApiError, so callers decide how to surface it.
 */
import type { components } from "@spearmint/contracts/v2";
import { v2Fetch, v2Json } from "~lib/v2-api";
import type { PickerOption, TicketDetail, TicketFile } from "./types";
import { buildBusinessUnitOptions, toApiPriority } from "./utils";

const enc = (id: string) => encodeURIComponent(id);

export const ticketPath = (id: string, portal = false) =>
  portal ? `/api/v2/tickets/portal/${enc(id)}` : `/api/v2/tickets/${enc(id)}`;

export function fetchTicket(id: string, portal = false): Promise<TicketDetail> {
  return v2Json<TicketDetail>(ticketPath(id, portal));
}

export type TicketPatch = Omit<
  components["schemas"]["UpdateStaffTicketRequest"],
  "priority"
> & {
  priority?: string;
};

export function patchTicket(id: string, patch: TicketPatch): Promise<unknown> {
  const { priority, ...rest } = patch;
  const body: components["schemas"]["UpdateStaffTicketRequest"] = {
    ...rest,
    ...(priority !== undefined ? { priority: toApiPriority(priority) } : {}),
  };
  return v2Json(ticketPath(id), { method: "PATCH", body: JSON.stringify(body) });
}

export function setTicketBusinessUnit(id: string, businessUnitId: string | null) {
  return v2Json(`${ticketPath(id)}/business-unit`, {
    method: "PUT",
    body: JSON.stringify({ businessUnitId }),
  });
}

export function removeTicket(id: string) {
  return v2Json(ticketPath(id), { method: "DELETE" });
}

export function postComment(id: string, text: string, portal: boolean) {
  return v2Json(`${ticketPath(id, portal)}/comments`, {
    method: "POST",
    body: JSON.stringify(portal ? { text } : { text, public: true }),
  });
}

export async function listFiles(id: string): Promise<TicketFile[]> {
  const data = await v2Json<{ items?: TicketFile[] }>(
    `/api/v2/storage/tickets/${enc(id)}/files`
  );
  return (data.items || []).map((f) => ({
    ...f,
    url: `/api/v2/storage/files/${f.id}/download`,
  }));
}

export async function uploadFile(id: string, file: File): Promise<void> {
  const form = new FormData();
  form.append("file", file);
  await v2Fetch(`/api/v2/storage/tickets/${enc(id)}/files`, {
    method: "POST",
    body: form,
  });
}

export async function deleteFile(fileId: string): Promise<void> {
  await v2Fetch(`/api/v2/storage/files/${enc(fileId)}`, { method: "DELETE" });
}

export async function listUsers(): Promise<any[]> {
  const data = await v2Json<{ items?: any[] }>("/api/v2/identity/users");
  return data.items || [];
}

export async function listBusinessUnitOptions(): Promise<PickerOption[]> {
  const data = await v2Json<{ items?: any[] }>("/api/v2/tenancy/clients");
  return buildBusinessUnitOptions(data.items);
}
