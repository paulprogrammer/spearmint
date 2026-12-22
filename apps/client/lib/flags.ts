/** Feature flag catalogue and pure helpers. Storage lives in store/flags.tsx. */

export type FlagKey =
  | "keyboard_shortcuts_hide"
  | "name_hide"
  | "email_hide"
  | "ticket_enter_to_send";

export interface FlagDefinition {
  key: FlagKey;
  name: string;
  description: string;
  default: boolean;
}

export const FLAG_DEFINITIONS: readonly FlagDefinition[] = [
  {
    key: "keyboard_shortcuts_hide",
    name: "Hide Keyboard Shortcuts",
    description: "Hide keyboard shortcuts",
    default: false,
  },
  {
    key: "name_hide",
    name: "Hide Name in Create",
    description: "Hide name field in create a new issue",
    default: false,
  },
  {
    key: "email_hide",
    name: "Hide Email in Create",
    description: "Hide email field in create a new issue",
    default: false,
  },
  {
    key: "ticket_enter_to_send",
    name: "Enter to Send in Tickets",
    description:
      "Press Enter to send messages in ticket conversations (Shift+Enter for newline).",
    default: false,
  },
];

export type FlagState = Record<FlagKey, boolean>;

export const DEFAULT_FLAGS: FlagState = Object.fromEntries(
  FLAG_DEFINITIONS.map((d) => [d.key, d.default])
) as FlagState;

/** Keep only known keys with boolean values; fill the rest from defaults. */
export function sanitizeFlags(raw: unknown): FlagState {
  const out = { ...DEFAULT_FLAGS };
  if (raw && typeof raw === "object") {
    for (const def of FLAG_DEFINITIONS) {
      const v = (raw as Record<string, unknown>)[def.key];
      if (typeof v === "boolean") out[def.key] = v;
    }
  }
  return out;
}
