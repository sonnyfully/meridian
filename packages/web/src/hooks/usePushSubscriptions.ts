"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createPaperPushSubscription,
  deletePaperPushSubscription,
  getPaperPushSubscriptions,
} from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { CreatePaperPushSubscriptionRequest } from "@/types/api";

export function usePushSubscriptions() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-push-subscriptions", settings.apiBaseUrl, settings.paperAccountId],
    queryFn: () => getPaperPushSubscriptions(settings.apiBaseUrl, settings.paperAccountId),
  });
}

export function useCreatePushSubscription() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: CreatePaperPushSubscriptionRequest) =>
      createPaperPushSubscription(settings.apiBaseUrl, settings.paperAccountId, request),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["paper-push-subscriptions", settings.apiBaseUrl, settings.paperAccountId],
      });
    },
  });
}

export function useDeletePushSubscription() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (subscriptionId: string) =>
      deletePaperPushSubscription(settings.apiBaseUrl, settings.paperAccountId, subscriptionId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["paper-push-subscriptions", settings.apiBaseUrl, settings.paperAccountId],
      });
    },
  });
}
