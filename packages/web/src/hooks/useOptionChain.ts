"use client";

import { useQuery } from "@tanstack/react-query";

import { getOptionChain, getVolSurface } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { ProfileMode } from "@/types/api";

export function useOptionChain(ticker: string, profile: ProfileMode, enabled = true) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["option-chain", settings.apiBaseUrl, ticker, profile],
    queryFn: () => getOptionChain(settings.apiBaseUrl, ticker, profile),
    enabled: Boolean(ticker) && enabled,
    staleTime: 60_000
  });
}

export function useVolSurface(ticker: string, profile: ProfileMode) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["vol-surface", settings.apiBaseUrl, ticker, profile],
    queryFn: () => getVolSurface(settings.apiBaseUrl, ticker, profile),
    enabled: Boolean(ticker),
    staleTime: 60_000
  });
}
