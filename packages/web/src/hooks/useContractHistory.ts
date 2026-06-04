"use client";

import { useQuery } from "@tanstack/react-query";

import { getContractHistory } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function useContractHistory(
  ticker: string,
  range: "1h" | "4h" | "1d" | "1w",
  selection?: {
    expiry?: string;
    strike?: number;
    optionType?: "call" | "put";
  },
  enabled = true
) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contract-history", settings.apiBaseUrl, ticker, range, selection?.expiry, selection?.strike, selection?.optionType],
    queryFn: () => getContractHistory(settings.apiBaseUrl, ticker, range, selection),
    enabled: Boolean(ticker) && enabled,
    placeholderData: (previous) => previous,
    staleTime: 30_000
  });
}
