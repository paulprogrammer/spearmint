import { Ticket } from '@/shadcn/types/tickets';
import { toast } from "../hooks/use-toast";

export function useTicketActions(token: string, refetch: () => void) {
  const updateTicketStatus = async (ticket: Ticket) => {
    try {
      const response = await fetch(`/api/v2/tickets/${encodeURIComponent(ticket.id)}`, {
        method: "PATCH",
        credentials: "include",
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ isComplete: !ticket.isComplete }),
      });

      if (!response.ok) throw new Error('Failed to update status');

      toast({
        title: ticket.isComplete ? "Issue re-opened" : "Issue closed",
        description: "The status of the issue has been updated.",
        duration: 3000,
      });
      
      refetch();
    } catch (error) {
      toast({
        title: "Error",
        description: "Failed to update status",
        variant: "destructive",
        duration: 3000,
      });
    }
  };

  const updateTicketAssignee = async (ticketId: string, userId?: string) => {
    try {
      const response = await fetch(`/api/v2/tickets/${encodeURIComponent(ticketId)}`, {
        method: "PATCH",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          assignedToId: userId || null,
        }),
      });

      if (!response.ok) throw new Error("Failed to update assignee");

      toast({
        title: "Assignee updated",
        description: `Transferred issue successfully`,
        duration: 3000,
      });
      refetch();
    } catch (error) {
      toast({
        title: "Error",
        description: "Failed to update assignee",
        variant: "destructive",
        duration: 3000,
      });
    }
  };

  const updateTicketPriority = async (ticket: Ticket, priority: string) => {
    try {
      const v2Priority = priority.toLowerCase() === "medium" ? "normal" : priority.toLowerCase();
      const displayPriority = priority.toLowerCase() === "medium" ? "Medium" : v2Priority;

      const response = await fetch(`/api/v2/tickets/${encodeURIComponent(ticket.id)}`, {
        method: "PATCH",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          priority: v2Priority,
        }),
      });

      if (!response.ok) throw new Error("Failed to update priority");

      toast({
        title: "Priority updated",
        description: `Ticket priority set to ${displayPriority}`,
        duration: 3000,
      });
      refetch();
    } catch (error) {
      toast({
        title: "Error",
        description: "Failed to update priority",
        variant: "destructive",
        duration: 3000,
      });
    }
  };

  const updateTicketWorkflowStatus = async (ticket: Ticket, status: string) => {
    try {
      const response = await fetch(`/api/v2/tickets/${encodeURIComponent(ticket.id)}`, {
        method: "PATCH",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          isComplete: status === "closed" || status === "resolved",
        }),
      });

      if (!response.ok) throw new Error("Failed to update status");

      toast({
        title: "Status updated",
        description: `Ticket moved to ${status.replace("_", " ")}`,
        duration: 3000,
      });
      refetch();
    } catch (error) {
      toast({
        title: "Error",
        description: "Failed to update status",
        variant: "destructive",
        duration: 3000,
      });
    }
  };

  const deleteTicket = async (ticketId: string) => {
    try {
      const response = await fetch(`/api/v2/tickets/${encodeURIComponent(ticketId)}`, {
        method: "DELETE",
        credentials: "include",
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      });

      if (!response.ok) throw new Error("Failed to delete ticket");

      toast({
        title: "Ticket deleted",
        description: "The ticket has been deleted successfully",
        duration: 3000,
      });
      refetch();
    } catch (error) {
      toast({
        title: "Error",
        description: "Failed to delete ticket",
        variant: "destructive",
        duration: 3000,
      });
    }
  };

  return {
    updateTicketStatus,
    updateTicketAssignee,
    updateTicketPriority,
    updateTicketWorkflowStatus,
    deleteTicket
  };
}
