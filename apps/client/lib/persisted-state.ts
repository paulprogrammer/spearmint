import { Dispatch, SetStateAction, useCallback, useEffect, useRef, useState } from "react";

const NAMESPACE = "pepperminto:v1:";

function readStorage<T>(key: string): T | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = window.localStorage.getItem(NAMESPACE + key);
    return raw === null ? undefined : (JSON.parse(raw) as T);
  } catch (err) {
    console.warn(`usePersistedState: could not read "${key}", using default`, err);
    return undefined;
  }
}

export function removePersisted(key: string): void {
  try {
    window.localStorage.removeItem(NAMESPACE + key);
  } catch (err) {
    console.warn(`removePersisted: could not clear "${key}"`, err);
  }
}

export interface PersistedOptions<T> {
  /** Reject stored values of the wrong shape (falls back to the default). */
  validate?: (value: unknown) => value is T;
}

/**
 * useState backed by namespaced, versioned localStorage with safe JSON parsing.
 * Failures are logged (not thrown) and the default value is used.
 */
export function usePersistedState<T>(
  key: string,
  defaultValue: T,
  { validate }: PersistedOptions<T> = {}
): [T, Dispatch<SetStateAction<T>>, () => void] {
  const [value, setValue] = useState<T>(() => {
    const stored = readStorage<T>(key);
    if (stored === undefined) return defaultValue;
    if (validate && !validate(stored)) return defaultValue;
    return stored;
  });

  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    try {
      window.localStorage.setItem(NAMESPACE + key, JSON.stringify(value));
    } catch (err) {
      console.warn(`usePersistedState: could not save "${key}"`, err);
    }
  }, [key, value]);

  const reset = useCallback(() => {
    setValue(defaultValue);
    removePersisted(key);
  }, [key]);

  return [value, setValue, reset];
}

export const isStringArray = (v: unknown): v is string[] =>
  Array.isArray(v) && v.every((x) => typeof x === "string");
