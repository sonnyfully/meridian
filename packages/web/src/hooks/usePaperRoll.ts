"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { submitPaperRoll } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { PaperRollRequest } from "@/types/api";

export function usePaperRoll() {
  const queryClient = useQueryClient();
  const { settings } = useSettings();

  return useMutation({
    mutationFn: async (request: PaperRollRequest) =>
      submitPaperRoll(settings.apiBaseUrl, settings.paperAccountId, request),
    onSuccess: async (_, request) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["paper-portfolio"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-orders"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-risk"] }),
        queryClient.invalidateQueries({
          queryKey: ["option-chain", settings.apiBaseUrl, request.underlying_ticker]
        })
      ]);
    }
  });
}
