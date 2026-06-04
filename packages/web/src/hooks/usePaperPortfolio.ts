"use client";

import { useQuery } from "@tanstack/react-query";

import { getEvents, getPaperPortfolio } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function usePaperPortfolio() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-portfolio", settings.apiBaseUrl, settings.paperAccountId],
    queryFn: () => getPaperPortfolio(settings.apiBaseUrl, settings.paperAccountId),
    refetchInterval: 30_000,
    staleTime: 20_000
  });
}

export function useEvents(ticker: string, enabled = true) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["events", settings.apiBaseUrl, ticker],
    queryFn: () => getEvents(settings.apiBaseUrl, ticker),
    enabled: Boolean(ticker) && enabled,
    staleTime: 60_000
  });
}
