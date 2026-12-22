import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useDebounce } from "use-debounce";
import { toast } from "@/shadcn/hooks/use-toast";
import { useRouter } from "~lib/router";
import * as api from "./api";
import type { PickerOption, TicketDetail, TicketFile, TicketUser } from "./types";
import { errorMessage } from "./utils";

export interface SendResult {
  commentSent: boolean;
  failedFiles: File[];
}

const POLL_MS = 3000;

/**
 * All server state and mutations for the ticket details page.
 * Every mutation surfaces failures as a destructive toast and resolves to a
 * boolean, so views never deal with exceptions.
 */
export function useTicketDetail(ticketId: string | undefined, viewer: TicketUser | undefined) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const portalApi = Boolean(viewer?.external_user);
  const ready = Boolean(ticketId && viewer);

  const ticketKey = ["ticket", ticketId, portalApi] as const;
  const filesKey = ["ticket-files", ticketId] as const;

  const ticketQuery = useQuery({
    queryKey: ticketKey,
    queryFn: () => api.fetchTicket(ticketId!, portalApi),
    enabled: ready,
    refetchInterval: POLL_MS,
  });
  const filesQuery = useQuery({
    queryKey: filesKey,
    queryFn: () => api.listFiles(ticketId!),
    enabled: ready,
    refetchInterval: POLL_MS,
  });
  const users = useQuery({
    queryKey: ["ticket-users"],
    queryFn: api.listUsers,
    enabled: ready && !portalApi,
    staleTime: 60_000,
  });
  const businessUnits = useQuery({
    queryKey: ["ticket-business-units"],
    queryFn: api.listBusinessUnitOptions,
    enabled: ready && !portalApi,
    staleTime: 60_000,
  });

  const ticket: TicketDetail | undefined = ticketQuery.data;
  const files: TicketFile[] = filesQuery.data ?? [];

  const refresh = useCallback(
    () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["ticket", ticketId] }),
        queryClient.invalidateQueries({ queryKey: filesKey }),
      ]),
    [queryClient, ticketId]
  );

  /** Run a mutation; toast the outcome; refresh on success. */
  const act = useCallback(
    async (
      fn: () => Promise<unknown>,
      failure: string,
      success?: { title: string; description: string }
    ): Promise<boolean> => {
      try {
        await fn();
      } catch (err) {
        toast({ variant: "destructive", title: "Error", description: errorMessage(err, failure) });
        return false;
      }
      if (success) toast({ ...success, duration: 3000 });
      await refresh();
      return true;
    },
    [refresh]
  );

  // Title: local draft, saved 500ms after the last keystroke.
  const [titleDraft, setTitleDraft] = useState<string | undefined>(undefined);
  const [debouncedTitle] = useDebounce(titleDraft, 500);
  useEffect(() => setTitleDraft(undefined), [ticketId]);
  useEffect(() => {
    const next = debouncedTitle?.trim();
    if (!ticket || !next || next === ticket.title) return;
    act(() => api.patchTicket(ticket.id, { title: next }), "Failed to update title");
  }, [debouncedTitle]);

  const id = ticket?.id ?? ticketId;

  return {
    ticket,
    files,
    users: users.data as PickerOption[] | undefined,
    businessUnits: businessUnits.data,
    isLoading: ticketQuery.isLoading,
    isError: ticketQuery.isError,
    error: ticketQuery.error,
    isSuccess: ticketQuery.isSuccess,

    title: titleDraft ?? ticket?.title ?? "",
    setTitle: setTitleDraft,

    changePriority: (option: PickerOption) =>
      act(
        () => api.patchTicket(id!, { priority: option.value }),
        "Failed to update priority",
        { title: "Priority updated", description: `Ticket priority set to ${option.value}` }
      ),
    assign: (user: PickerOption | null) =>
      act(() => api.patchTicket(id!, { assignedToId: user?.id ?? null }), "Failed to update assignee", {
        title: "Assignee updated",
        description: "Transferred issue successfully",
      }),
    changeBusinessUnit: (option: PickerOption | null) =>
      act(() => api.setTicketBusinessUnit(id!, option?.id ?? null), "Failed to transfer business unit"),
    toggleComplete: () =>
      act(
        () => api.patchTicket(id!, { isComplete: !ticket?.isComplete }),
        "Failed to update status",
        {
          title: ticket?.isComplete ? "Issue re-opened" : "Issue closed",
          description: "The status of the issue has been updated.",
        }
      ),
    setPublic: (isPublic: boolean) =>
      act(() => api.patchTicket(id!, { public: isPublic }), "Failed to update visibility"),
    deleteTicket: async () => {
      const ok = await act(() => api.removeTicket(id!), "Failed to delete issue", {
        title: "Issue Deleted",
        description: "The issue has been deleted",
      });
      if (ok) router.push("/issues");
    },
    deleteFile: (file: TicketFile) =>
      act(() => api.deleteFile(file.id), "Unable to delete file.", {
        title: "Attachment removed",
        description: "The file has been deleted.",
      }),

    /** Posts the text first so it appears above its attachments, then uploads files. */
    sendMessage: async (text: string, pending: File[]): Promise<SendResult> => {
      const body = text.trim();
      if (body) {
        const ok = await act(() => api.postComment(id!, body, portalApi), "Failed to add comment");
        if (!ok) return { commentSent: false, failedFiles: pending };
      }
      const failedFiles: File[] = [];
      for (const file of pending) {
        try {
          await api.uploadFile(id!, file);
        } catch (err) {
          failedFiles.push(file);
          toast({
            variant: "destructive",
            title: `Upload failed: ${file.name}`,
            description: errorMessage(err, "The attachment could not be uploaded. Please retry."),
          });
        }
      }
      if (pending.length) await refresh();
      return { commentSent: true, failedFiles };
    },
  };
}
