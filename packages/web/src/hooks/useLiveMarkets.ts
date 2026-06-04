"use client";

import { useQuery } from "@tanstack/react-query";

import { browseContracts, getKalshiStatus, getUnderlyingOrderbook } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function useBrowseContracts(cursor?: string, tickers?: string[], includeUnsupported = false) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contracts", "browse", settings.apiBaseUrl, cursor, tickers?.join(",") ?? "", includeUnsupported],
    queryFn: () =>
      browseContracts(settings.apiBaseUrl, {
        cursor,
        limit: 12,
        status: "open",
        tickers,
        includeUnsupported
      }),
    staleTime: 60_000
  });
}

export function useUnderlyingOrderbook(ticker: string, enabled = true) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contracts", "orderbook", settings.apiBaseUrl, ticker],
    queryFn: () => getUnderlyingOrderbook(settings.apiBaseUrl, ticker),
    enabled: enabled && Boolean(ticker),
    refetchInterval: 20_000,
    staleTime: 10_000
  });
}

export function useKalshiStatus() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contracts", "status", settings.apiBaseUrl],
    queryFn: () => getKalshiStatus(settings.apiBaseUrl),
    refetchInterval: 30_000,
    staleTime: 20_000
  });
}
