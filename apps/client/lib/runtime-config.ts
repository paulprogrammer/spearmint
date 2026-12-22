export interface SpearmintRuntimeConfig {
  BASE_URL?: string;
  DASHBOARD_URL?: string;
  KNOWLEDGE_BASE_URL?: string;
  API_BASE_URL?: string;
}

declare global {
  interface Window {
    __SPEARMINT_CONFIG__?: SpearmintRuntimeConfig;
  }
}

function clean(value: string | undefined | null): string {
  if (!value) return "";
  const trimmed = value.trim();
  // Guard against unrendered template placeholders like "${BASE_URL}"
  if (/^\$\{[A-Z0-9_]+\}$/.test(trimmed)) return "";
  return trimmed;
}

export function getRuntimeConfig(): Required<SpearmintRuntimeConfig> {
  const cfg =
    typeof window !== "undefined" ? window.__SPEARMINT_CONFIG__ : undefined;
  return {
    BASE_URL: clean(cfg?.BASE_URL),
    DASHBOARD_URL: clean(cfg?.DASHBOARD_URL),
    KNOWLEDGE_BASE_URL: clean(cfg?.KNOWLEDGE_BASE_URL),
    API_BASE_URL: clean(cfg?.API_BASE_URL),
  };
}

export function getBaseUrl(fallback = "/"): string {
  return getRuntimeConfig().BASE_URL || fallback;
}

export function getDashboardUrl(fallback = "/"): string {
  return getRuntimeConfig().DASHBOARD_URL || fallback;
}

export function getKnowledgeBaseUrl(fallback = ""): string {
  return getRuntimeConfig().KNOWLEDGE_BASE_URL || fallback;
}

export function getHelpCenterUrl(fallback = "/knowledge-base"): string {
  const cfg = getRuntimeConfig();
  return cfg.KNOWLEDGE_BASE_URL || cfg.BASE_URL || fallback;
}
