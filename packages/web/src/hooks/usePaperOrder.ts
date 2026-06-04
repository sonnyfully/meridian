"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ApiError, submitPaperOrder } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { PaperOrderRequest } from "@/types/api";

export function usePaperOrder() {
  const queryClient = useQueryClient();
  const { settings } = useSettings();

  return useMutation({
    mutationFn: async (order: PaperOrderRequest) =>
      submitPaperOrder(settings.apiBaseUrl, settings.paperAccountId, order),
    onSuccess: async (_, order) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["paper-portfolio"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-orders"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-risk"] }),
        queryClient.invalidateQueries({
          queryKey: ["option-chain", settings.apiBaseUrl, order.underlying_ticker]
        })
      ]);
    },
    onError: (error) => {
      if (error instanceof ApiError) {
        return error;
      }
    }
  });
}
