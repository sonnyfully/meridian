"use client";

import { useQuery } from "@tanstack/react-query";

import { getContract, getContracts } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function useContracts(seriesTicker?: string) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contracts", settings.apiBaseUrl, seriesTicker],
    queryFn: () => getContracts(settings.apiBaseUrl, seriesTicker)
  });
}

export function useContract(ticker: string) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["contract", settings.apiBaseUrl, ticker],
    queryFn: () => getContract(settings.apiBaseUrl, ticker),
    enabled: Boolean(ticker)
  });
}
