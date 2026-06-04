"use client";

import { useQuery } from "@tanstack/react-query";

import { getPaperRisk } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function usePaperRisk() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-risk", settings.apiBaseUrl, settings.paperAccountId],
    queryFn: () => getPaperRisk(settings.apiBaseUrl, settings.paperAccountId),
    refetchInterval: 30_000,
    staleTime: 20_000
  });
}
