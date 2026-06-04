import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsForm } from "@/components/settings/settings-form";
import { AlertCenterProvider } from "@/providers/alert-center-provider";
import { SettingsProvider } from "@/providers/settings-provider";
import type { PaperAlertConfig, SimulationState } from "@/types/api";

const kalshiStatus = {
  enabled: false,
  auth_configured: false,
  rest_base_url: "https://example.test",
  websocket_url: null,
  websocket_connected: false,
  subscribed_tickers: [],
  subscribed_orderbook_tickers: [],
  last_message_at: null,
  last_error: null
};

class MockWebSocket {
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(public readonly url: string) {
    window.setTimeout(() => {
      this.onopen?.();
      this.onmessage?.({ data: JSON.stringify({ type: "connected", account_id: "paper-local" }) } as MessageEvent);
    }, 0);
  }

  close() {
    this.onclose?.();
  }
}

function renderWithProviders() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <SettingsProvider>
        <AlertCenterProvider>
          <SettingsForm />
        </AlertCenterProvider>
      </SettingsProvider>
    </QueryClientProvider>
  );
}

describe("SettingsForm", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("disables simulation controls when simulation is unavailable", async () => {
    const unavailable: SimulationState = {
      enabled: false,
      running: false,
      speed_multiplier: 1,
      base_tick_interval_seconds: 0,
      effective_tick_interval_seconds: 0,
      market_source_mode: "live"
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/simulation")) {
          return new Response(JSON.stringify(unavailable), { status: 200 });
        }
        if (url.endsWith("/contracts/status")) {
          return new Response(JSON.stringify(kalshiStatus), { status: 200 });
        }
        if (url.endsWith("/paper/alerts")) {
          return new Response(JSON.stringify({ alerts: [] }), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/events")) {
          return new Response(JSON.stringify({ events: [] }), { status: 200 });
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders();

    expect(await screen.findByText(/Simulation is unavailable while market source mode is live/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resume simulation" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Pause simulation" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reset demo markets" })).toBeDisabled();
  });

  it("updates displayed simulation state after control actions", async () => {
    let state: SimulationState = {
      enabled: true,
      running: true,
      speed_multiplier: 1,
      base_tick_interval_seconds: 5,
      effective_tick_interval_seconds: 5,
      market_source_mode: "demo"
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/simulation") && method === "GET") {
          return new Response(JSON.stringify(state), { status: 200 });
        }
        if (url.endsWith("/contracts/status") && method === "GET") {
          return new Response(JSON.stringify(kalshiStatus), { status: 200 });
        }
        if (url.endsWith("/paper/alerts") && method === "GET") {
          return new Response(JSON.stringify({ alerts: [] }), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/events") && method === "GET") {
          return new Response(JSON.stringify({ events: [] }), { status: 200 });
        }
        if (url.endsWith("/simulation/stop") && method === "POST") {
          state = { ...state, running: false };
          return new Response(JSON.stringify(state), { status: 200 });
        }
        if (url.endsWith("/simulation/speed") && method === "POST") {
          state = { ...state, speed_multiplier: 5, effective_tick_interval_seconds: 1 };
          return new Response(JSON.stringify(state), { status: 200 });
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders();

    expect(await screen.findByText(/Running in demo mode at 1x speed/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Pause simulation" }));
    await waitFor(() => {
      expect(screen.getByText(/Paused in demo mode at 1x speed/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "5x" }));
    await waitFor(() => {
      expect(screen.getByText(/Paused in demo mode at 5x speed/)).toBeInTheDocument();
    });
  });

  it("creates, disables, edits, and deletes alert rules", async () => {
    let alerts: PaperAlertConfig[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/simulation") && method === "GET") {
          return new Response(
            JSON.stringify({
              enabled: true,
              running: true,
              speed_multiplier: 1,
              base_tick_interval_seconds: 5,
              effective_tick_interval_seconds: 5,
              market_source_mode: "demo"
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/contracts/status")) {
          return new Response(JSON.stringify(kalshiStatus), { status: 200 });
        }
        if (url.endsWith("/paper/alerts") && method === "GET") {
          return new Response(JSON.stringify({ alerts }), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/events") && method === "GET") {
          return new Response(JSON.stringify({ events: [] }), { status: 200 });
        }
        if (url.endsWith("/paper/alerts") && method === "POST") {
          const body = JSON.parse(String(init?.body));
          const created: PaperAlertConfig = {
            id: "alert-1",
            enabled: true,
            type: body.type,
            ticker: body.ticker,
            settings: body.settings,
            cooldown_seconds: body.cooldown_seconds,
            created_at: "2026-04-01T16:00:00Z",
            updated_at: "2026-04-01T16:00:00Z"
          };
          alerts = [created];
          return new Response(JSON.stringify(created), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/alert-1") && method === "PATCH") {
          const body = JSON.parse(String(init?.body));
          alerts = alerts.map((alert) => ({
            ...alert,
            ...body,
            updated_at: "2026-04-01T16:05:00Z"
          }));
          return new Response(JSON.stringify(alerts[0]), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/alert-1") && method === "DELETE") {
          const deleted = alerts[0];
          alerts = [];
          return new Response(JSON.stringify(deleted), { status: 200 });
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders();

    expect(await screen.findByText("Alerts")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Create alert" }));

    await waitFor(() => {
      expect(screen.getByText("price cross")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Enable" })).toBeInTheDocument();
    });

    fireEvent.change(screen.getAllByDisplayValue("300")[1], { target: { value: "600" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(screen.getByDisplayValue("600")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => {
      expect(screen.getByText("No alert rules yet.")).toBeInTheDocument();
    });
  });

  it("keeps alert creation disabled until the active form inputs are valid", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/simulation") && method === "GET") {
          return new Response(
            JSON.stringify({
              enabled: true,
              running: true,
              speed_multiplier: 1,
              base_tick_interval_seconds: 5,
              effective_tick_interval_seconds: 5,
              market_source_mode: "demo"
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/contracts/status") && method === "GET") {
          return new Response(JSON.stringify(kalshiStatus), { status: 200 });
        }
        if (url.endsWith("/paper/alerts") && method === "GET") {
          return new Response(JSON.stringify({ alerts: [] }), { status: 200 });
        }
        if (url.endsWith("/paper/alerts/events") && method === "GET") {
          return new Response(JSON.stringify({ events: [] }), { status: 200 });
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders();

    const createButton = await screen.findByRole("button", { name: "Create alert" });
    expect(createButton).toBeEnabled();

    fireEvent.change(screen.getByLabelText("Target price"), { target: { value: "1.5" } });
    expect(createButton).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Target price"), { target: { value: "0.45" } });
    expect(createButton).toBeEnabled();
  });
});
