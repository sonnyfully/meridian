"use client";

import { useQuery } from "@tanstack/react-query";

import { postPaperRiskWhatIf } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";

export function usePaperRiskWhatIf(ticker: string | null, shockedMid: number | null, enabled: boolean) {
  const { settings } = useSettings();

  return useQuery({
    queryKey: ["paper-risk-what-if", settings.apiBaseUrl, settings.paperAccountId, ticker, shockedMid],
    queryFn: () =>
      postPaperRiskWhatIf(settings.apiBaseUrl, settings.paperAccountId, {
        ticker: ticker ?? "",
        shocked_mid: shockedMid ?? 0.5,
      }),
    enabled: enabled && Boolean(ticker) && shockedMid != null,
  });
}
