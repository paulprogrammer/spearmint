import React from "react";
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { FeatureFlagsProvider, useFlags } from "../flags";

describe("FeatureFlagsProvider", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("throws when useFlags is called outside FeatureFlagsProvider", () => {
    expect(() => renderHook(() => useFlags())).toThrow(/FeatureFlagsProvider/);
  });

  it("toggles flags and persists sanitized state under pepperminto:v1:flags", () => {
    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <FeatureFlagsProvider>{children}</FeatureFlagsProvider>
    );
    const { result } = renderHook(() => useFlags(), { wrapper });

    expect(result.current.isEnabled("ticket_enter_to_send")).toBe(false);

    act(() => {
      result.current.setFlag("ticket_enter_to_send", true);
    });

    expect(result.current.isEnabled("ticket_enter_to_send")).toBe(true);
    const stored = JSON.parse(window.localStorage.getItem("pepperminto:v1:flags") || "{}");
    expect(stored.ticket_enter_to_send).toBe(true);
  });
});
