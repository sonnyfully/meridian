"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createPaperAlert,
  deletePaperAlert,
  getPaperAlerts,
  updatePaperAlert,
} from "@/lib/api";
import type { CreatePaperAlertRequest, UpdatePaperAlertRequest } from "@/types/api";
import { useSettings } from "@/providers/settings-provider";

export function usePaperAlerts() {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-alerts", settings.apiBaseUrl, settings.paperAccountId],
    queryFn: () => getPaperAlerts(settings.apiBaseUrl, settings.paperAccountId),
  });
}

export function useCreatePaperAlert() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: CreatePaperAlertRequest) =>
      createPaperAlert(settings.apiBaseUrl, settings.paperAccountId, request),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["paper-alerts", settings.apiBaseUrl, settings.paperAccountId] });
    },
  });
}

export function useUpdatePaperAlert() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ alertId, request }: { alertId: string; request: UpdatePaperAlertRequest }) =>
      updatePaperAlert(settings.apiBaseUrl, settings.paperAccountId, alertId, request),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["paper-alerts", settings.apiBaseUrl, settings.paperAccountId] });
    },
  });
}

export function useDeletePaperAlert() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (alertId: string) => deletePaperAlert(settings.apiBaseUrl, settings.paperAccountId, alertId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["paper-alerts", settings.apiBaseUrl, settings.paperAccountId] });
    },
  });
}
