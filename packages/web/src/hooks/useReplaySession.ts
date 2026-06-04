"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createPaperReplaySession,
  deletePaperReplaySession,
  getPaperReplaySession,
  seekPaperReplaySession,
  submitPaperReplayOrder,
} from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type {
  CreatePaperReplaySessionRequest,
  PaperReplayOrderRequest,
  PaperReplaySeekRequest,
} from "@/types/api";

export function useReplaySession(sessionId: string | null) {
  const { settings } = useSettings();
  return useQuery({
    queryKey: ["paper-replay-session", settings.apiBaseUrl, sessionId],
    queryFn: () => getPaperReplaySession(settings.apiBaseUrl, sessionId as string),
    enabled: Boolean(sessionId),
  });
}

export function useCreateReplaySession() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: CreatePaperReplaySessionRequest) =>
      createPaperReplaySession(settings.apiBaseUrl, request),
    onSuccess: async (session) => {
      queryClient.setQueryData(["paper-replay-session", settings.apiBaseUrl, session.session_id], session);
    },
  });
}

export function useSeekReplaySession() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, request }: { sessionId: string; request: PaperReplaySeekRequest }) =>
      seekPaperReplaySession(settings.apiBaseUrl, sessionId, request),
    onSuccess: async (session) => {
      queryClient.setQueryData(["paper-replay-session", settings.apiBaseUrl, session.session_id], session);
    },
  });
}

export function useSubmitReplayOrder() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, request }: { sessionId: string; request: PaperReplayOrderRequest }) =>
      submitPaperReplayOrder(settings.apiBaseUrl, sessionId, request),
    onSuccess: async (result) => {
      queryClient.setQueryData(["paper-replay-session", settings.apiBaseUrl, result.session.session_id], result.session);
    },
  });
}

export function useDeleteReplaySession() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: string) => deletePaperReplaySession(settings.apiBaseUrl, sessionId),
    onSuccess: async (_, sessionId) => {
      queryClient.removeQueries({ queryKey: ["paper-replay-session", settings.apiBaseUrl, sessionId] });
    },
  });
}
