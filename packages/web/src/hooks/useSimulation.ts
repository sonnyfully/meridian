"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getSimulationState,
  resetSimulation,
  setSimulationSpeed,
  startSimulation,
  stopSimulation
} from "@/lib/api";
import { useSettings } from "@/providers/settings-provider";
import type { SimulationSpeedMultiplier } from "@/types/api";

export function useSimulation() {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  const queryKey = ["simulation", settings.apiBaseUrl] as const;

  const simulationQuery = useQuery({
    queryKey,
    queryFn: () => getSimulationState(settings.apiBaseUrl)
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey });
  };

  const startMutation = useMutation({
    mutationFn: () => startSimulation(settings.apiBaseUrl),
    onSuccess: invalidate
  });

  const stopMutation = useMutation({
    mutationFn: () => stopSimulation(settings.apiBaseUrl),
    onSuccess: invalidate
  });

  const speedMutation = useMutation({
    mutationFn: (speedMultiplier: SimulationSpeedMultiplier) =>
      setSimulationSpeed(settings.apiBaseUrl, { speed_multiplier: speedMultiplier }),
    onSuccess: invalidate
  });

  const resetMutation = useMutation({
    mutationFn: () => resetSimulation(settings.apiBaseUrl),
    onSuccess: invalidate
  });

  return {
    simulationQuery,
    startMutation,
    stopMutation,
    speedMutation,
    resetMutation
  };
}
