import type { AppSettings } from "@/types/api";

export const DEFAULT_API_BASE_URL =
  process.env.NEXT_PUBLIC_MERIDIAN_API_BASE_URL || "http://127.0.0.1:8000";
export const SETTINGS_STORAGE_KEY = "meridian.settings.v1";
export const SERVER_DEFAULT_ACCOUNT_ID = "paper-local";

function normalizeTheme(theme: string | undefined): AppSettings["theme"] {
  if (theme === "dark" || theme === "ink") {
    return "dark";
  }
  return "light";
}

function generateAccountId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `paper-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `paper-${Math.random().toString(36).slice(2, 10)}`;
}

export function defaultSettings(paperAccountId: string = SERVER_DEFAULT_ACCOUNT_ID): AppSettings {
  return {
    apiBaseUrl: DEFAULT_API_BASE_URL,
    paperAccountId,
    density: "comfortable",
    theme: "dark",
    lastProfile: "trading",
    browserNotificationsEnabled: false,
    backgroundPushEnabled: false,
    backgroundPushSubscriptionId: null,
  };
}

export function loadSettings(): AppSettings {
  if (typeof window === "undefined") {
    return defaultSettings();
  }
  const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
  if (!raw) {
    return defaultSettings(generateAccountId());
  }
  try {
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    return {
      ...defaultSettings(generateAccountId()),
      ...parsed,
      theme: normalizeTheme(parsed.theme)
    };
  } catch {
    return defaultSettings(generateAccountId());
  }
}

export function saveSettings(settings: AppSettings): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
}
