import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { isStringArray, usePersistedState } from "../persisted-state";

describe("usePersistedState", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("returns default value and persists updates under pepperminto:v1 namespace", () => {
    const { result } = renderHook(() => usePersistedState("view.mode", "list"));
    expect(result.current[0]).toBe("list");
    expect(window.localStorage.getItem("pepperminto:v1:view.mode")).toBeNull();

    act(() => {
      result.current[1]("kanban");
    });

    expect(result.current[0]).toBe("kanban");
    expect(window.localStorage.getItem("pepperminto:v1:view.mode")).toBe('"kanban"');
  });

  it("hydrates valid persisted JSON and rejects malformed values via validator", () => {
    window.localStorage.setItem("pepperminto:v1:filters.p", JSON.stringify(["high"]));
    const { result: valid } = renderHook(() =>
      usePersistedState<string[]>("filters.p", [], { validate: isStringArray })
    );
    expect(valid.current[0]).toEqual(["high"]);

    window.localStorage.setItem("pepperminto:v1:filters.bad", JSON.stringify([1, 2, 3]));
    const { result: invalid } = renderHook(() =>
      usePersistedState<string[]>("filters.bad", ["fallback"], { validate: isStringArray })
    );
    expect(invalid.current[0]).toEqual(["fallback"]);
  });

  it("falls back to default and warns on corrupt JSON, and supports reset()", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    window.localStorage.setItem("pepperminto:v1:corrupt", "{not-json");
    const { result } = renderHook(() => usePersistedState("corrupt", "safe"));
    expect(result.current[0]).toBe("safe");
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();

    act(() => result.current[1]("updated"));
    expect(window.localStorage.getItem("pepperminto:v1:corrupt")).toBe('"updated"');

    act(() => result.current[2]());
    expect(result.current[0]).toBe("safe");
  });
});
