import { Ticket } from '@/shadcn/types/tickets';
import { useEffect } from 'react';
import { isStringArray, usePersistedState } from '~lib/persisted-state';

export function useTicketFilters(tickets: Ticket[] = []) {
  const [selectedPriorities, setSelectedPriorities] = usePersistedState<string[]>("all.selectedPriorities", [], { validate: isStringArray });

  const [selectedStatuses, setSelectedStatuses] = usePersistedState<string[]>("all.selectedStatuses", [], { validate: isStringArray });
  // A ?filter=open|closed deep link overrides the stored selection once on mount.
  useEffect(() => {
    const filter = new URLSearchParams(window.location.search).get("filter");
    if (filter === "open" || filter === "closed") setSelectedStatuses([filter]);
  }, []);

  const [selectedAssignees, setSelectedAssignees] = usePersistedState<string[]>("all.selectedAssignees", [], { validate: isStringArray });
  useEffect(() => {
    const filter = new URLSearchParams(window.location.search).get("filter");
    if (filter === "unassigned") setSelectedAssignees(["Unassigned"]);
  }, []);

  const [selectedTypes, setSelectedTypes] = usePersistedState<string[]>("all.selectedTypes", [], { validate: isStringArray });

  const handlePriorityToggle = (priority: string) => {
    setSelectedPriorities((prev) =>
      prev.includes(priority)
        ? prev.filter((p) => p !== priority)
        : [...prev, priority]
    );
  };

  const handleStatusToggle = (status: string) => {
    setSelectedStatuses((prev) =>
      prev.includes(status)
        ? prev.filter((s) => s !== status)
        : [...prev, status]
    );
  };

  const handleAssigneeToggle = (assignee: string) => {
    setSelectedAssignees((prev) =>
      prev.includes(assignee)
        ? prev.filter((a) => a !== assignee)
        : [...prev, assignee]
    );
  };

  const clearFilters = () => {
    setSelectedPriorities([]);
    setSelectedStatuses([]);
    setSelectedAssignees([]);
    setSelectedTypes([]);
  };

  const handleTypeToggle = (type: string) => {
    const normalized = type.toLowerCase();
    setSelectedTypes((prev) =>
      prev.includes(normalized)
        ? prev.filter((t) => t !== normalized)
        : [...prev, normalized]
    );
  };

  const filteredTickets = tickets.filter((ticket) => {
    const raw = (ticket.priority || "").toLowerCase();
    const ticketPriority = (raw === "normal" || raw === "medium" ? "medium" : raw);
    const priorityMatch =
      selectedPriorities.length === 0 ||
      selectedPriorities.some((p) => p.toLowerCase() === ticketPriority);
    const statusMatch =
      selectedStatuses.length === 0 ||
      selectedStatuses.includes(ticket.isComplete ? "closed" : "open");
    const assigneeMatch =
      selectedAssignees.length === 0 ||
      selectedAssignees.includes(ticket.assignedTo?.name || "Unassigned");

    const typeValue = (ticket.type || "").toLowerCase();
    const typeMatch =
      selectedTypes.length === 0 || selectedTypes.includes(typeValue);

    return priorityMatch && statusMatch && assigneeMatch && typeMatch;
  });

  return {
    selectedPriorities,
    selectedStatuses,
    selectedAssignees,
    selectedTypes,
    handlePriorityToggle,
    handleStatusToggle,
    handleAssigneeToggle,
    handleTypeToggle,
    clearFilters,
    filteredTickets
  };
}
