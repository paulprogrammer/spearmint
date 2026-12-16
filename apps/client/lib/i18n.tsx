import enPeppermint from "../locales/en/peppermint.json";

const dict: Record<string, string> = enPeppermint as Record<string, string>;

export function useTranslation(_ns?: string) {
  const t = (key: string, vars?: Record<string, string | number>): string => {
    let value = dict[key] ?? key;
    if (vars && typeof value === "string") {
      for (const [k, v] of Object.entries(vars)) {
        value = value.replace(new RegExp(`{{\\s*${k}\\s*}}`, "g"), String(v));
      }
    }
    return value;
  };

  return { t, lang: "en" };
}

export default useTranslation;
