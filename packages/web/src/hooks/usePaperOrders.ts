"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { cancelPaperOrder, getPaperOrders, modifyPaperOrder } from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { ModifyPaperOrderRequest } from "@/types/api";

export function usePaperOrders() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-orders", settings.apiBaseUrl, settings.paperAccountId],
    queryFn: () => getPaperOrders(settings.apiBaseUrl, settings.paperAccountId),
    refetchInterval: 30_000,
    staleTime: 20_000
  });
}

export function useModifyPaperOrder() {
  const queryClient = useQueryClient();
  const { settings } = useSettings();

  return useMutation({
    mutationFn: ({ orderId, request }: { orderId: string; request: ModifyPaperOrderRequest }) =>
      modifyPaperOrder(settings.apiBaseUrl, settings.paperAccountId, orderId, request),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["paper-orders"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-portfolio"] })
      ]);
    }
  });
}

export function useCancelPaperOrder() {
  const queryClient = useQueryClient();
  const { settings } = useSettings();

  return useMutation({
    mutationFn: (orderId: string) => cancelPaperOrder(settings.apiBaseUrl, settings.paperAccountId, orderId),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["paper-orders"] }),
        queryClient.invalidateQueries({ queryKey: ["paper-portfolio"] })
      ]);
    }
  });
}
