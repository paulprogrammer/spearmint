import { describe, expect, it } from "vitest";
import { DEFAULT_FLAGS, FLAG_DEFINITIONS, sanitizeFlags } from "../flags";

describe("flags", () => {
  it("defaults all known flags to false", () => {
    for (const def of FLAG_DEFINITIONS) {
      expect(DEFAULT_FLAGS[def.key]).toBe(false);
    }
  });

  it("returns defaults for non-object inputs", () => {
    expect(sanitizeFlags(null)).toEqual(DEFAULT_FLAGS);
    expect(sanitizeFlags(undefined)).toEqual(DEFAULT_FLAGS);
    expect(sanitizeFlags("nope")).toEqual(DEFAULT_FLAGS);
  });

  it("keeps valid booleans and strips unknown or malformed keys", () => {
    const result = sanitizeFlags({
      ticket_enter_to_send: true,
      name_hide: "true", // wrong type -> fallback to default
      unknown_flag: true,
    });
    expect(result).toEqual({
      ...DEFAULT_FLAGS,
      ticket_enter_to_send: true,
    });
    expect("unknown_flag" in result).toBe(false);
  });
});
