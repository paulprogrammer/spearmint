import React, { createContext, useCallback, useContext, useMemo } from "react";
import { FlagKey, FlagState, DEFAULT_FLAGS, sanitizeFlags } from "~lib/flags";
import { usePersistedState } from "~lib/persisted-state";

interface FlagsContextValue {
  flags: FlagState;
  isEnabled: (key: FlagKey) => boolean;
  setFlag: (key: FlagKey, enabled: boolean) => void;
}

const FlagsContext = createContext<FlagsContextValue | undefined>(undefined);

/** The only place that touches flag storage. Consumers use `useFlags()`. */
export function FeatureFlagsProvider({ children }: { children: React.ReactNode }) {
  const [stored, setStored] = usePersistedState<FlagState>("flags", DEFAULT_FLAGS);
  const flags = useMemo(() => sanitizeFlags(stored), [stored]);

  const setFlag = useCallback(
    (key: FlagKey, enabled: boolean) =>
      setStored((prev) => ({ ...sanitizeFlags(prev), [key]: enabled })),
    [setStored]
  );
  const isEnabled = useCallback((key: FlagKey) => flags[key], [flags]);

  const value = useMemo(() => ({ flags, isEnabled, setFlag }), [flags, isEnabled, setFlag]);
  return <FlagsContext.Provider value={value}>{children}</FlagsContext.Provider>;
}

export function useFlags(): FlagsContextValue {
  const ctx = useContext(FlagsContext);
  if (!ctx) throw new Error("useFlags must be used within a FeatureFlagsProvider");
  return ctx;
}
