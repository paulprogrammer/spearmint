import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { useTicketFilters } from "../useTicketFilters";
import type { Ticket } from "@/shadcn/types/tickets";

const sampleTickets = [
  { id: "1", title: "A", priority: "high", isComplete: false, type: "bug", assignedTo: { name: "Alice" } },
  { id: "2", title: "B", priority: "low", isComplete: true, type: "feature", assignedTo: null },
] as unknown as Ticket[];

describe("useTicketFilters", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/issues");
  });

  it("filters tickets by priority, status, and clears all filters", () => {
    const { result } = renderHook(() => useTicketFilters(sampleTickets));
    expect(result.current.filteredTickets).toHaveLength(2);

    act(() => result.current.handlePriorityToggle("high"));
    expect(result.current.filteredTickets.map((t) => t.id)).toEqual(["1"]);

    act(() => result.current.handleStatusToggle("closed"));
    expect(result.current.filteredTickets).toHaveLength(0);

    act(() => result.current.clearFilters());
    expect(result.current.filteredTickets).toHaveLength(2);
  });

  it("applies ?filter=unassigned URL deep link on mount", () => {
    window.history.replaceState({}, "", "/issues?filter=unassigned");
    const { result } = renderHook(() => useTicketFilters(sampleTickets));
    expect(result.current.selectedAssignees).toEqual(["Unassigned"]);
    expect(result.current.filteredTickets.map((t) => t.id)).toEqual(["2"]);
  });
});
