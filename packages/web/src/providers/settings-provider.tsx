"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";

import { defaultSettings, loadSettings, saveSettings } from "@/lib/settings";
import type { AppSettings } from "@/types/api";

interface SettingsContextValue {
  settings: AppSettings;
  updateSettings: (next: Partial<AppSettings>) => void;
}

const SettingsContext = createContext<SettingsContextValue | null>(null);

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [settings, setSettings] = useState<AppSettings>(() => defaultSettings());
  const [isHydrated, setIsHydrated] = useState(false);

  useEffect(() => {
    const loaded = loadSettings();
    setSettings(loaded);
    document.documentElement.dataset.theme = loaded.theme;
    document.documentElement.dataset.density = loaded.density;
    setIsHydrated(true);
  }, []);

  useEffect(() => {
    if (!isHydrated) {
      return;
    }
    saveSettings(settings);
    document.documentElement.dataset.theme = settings.theme;
    document.documentElement.dataset.density = settings.density;
  }, [isHydrated, settings]);

  const value = useMemo<SettingsContextValue>(
    () => ({
      settings,
      updateSettings: (next) => setSettings((current) => ({ ...current, ...next }))
    }),
    [settings]
  );

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings(): SettingsContextValue {
  const context = useContext(SettingsContext);
  if (!context) {
    throw new Error("useSettings must be used within SettingsProvider");
  }
  return context;
}
