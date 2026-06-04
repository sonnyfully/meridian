import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TopNav } from "@/components/layout/top-nav";
import { AlertCenterProvider } from "@/providers/alert-center-provider";
import { SettingsProvider } from "@/providers/settings-provider";
import { SETTINGS_STORAGE_KEY } from "@/lib/settings";

const NotificationMock = vi.fn();

class MockWebSocket {
  static latest: MockWebSocket | null = null;

  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(public readonly url: string) {
    MockWebSocket.latest = this;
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
          <TopNav />
        </AlertCenterProvider>
      </SettingsProvider>
    </QueryClientProvider>
  );
}

describe("AlertCenterProvider", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({
        apiBaseUrl: "http://127.0.0.1:8000",
        paperAccountId: "paper-local",
        density: "comfortable",
        theme: "light",
        lastProfile: "trading",
        browserNotificationsEnabled: true
      })
    );
    vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
    Object.assign(NotificationMock, {
      permission: "granted" as NotificationPermission,
      requestPermission: vi.fn(async () => "granted" as const),
    });
    vi.stubGlobal("Notification", NotificationMock as unknown as typeof Notification);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    MockWebSocket.latest = null;
  });

  it("loads recent alert events, shows them in the inbox, and toasts new websocket alerts", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/paper/alerts/events")) {
          return new Response(
            JSON.stringify({
              events: [
                {
                  event_id: "event-1",
                  alert_id: "alert-1",
                  triggered_at: "2026-04-01T16:00:00Z",
                  title: "Existing alert",
                  message: "Loaded from history",
                  severity: "warning",
                  read: false
                }
              ]
            }),
            { status: 200 }
          );
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders();

    const alertsButton = await screen.findByRole("button", { name: /Alerts/i });
    fireEvent.click(alertsButton);
    expect(await screen.findByText("Existing alert")).toBeInTheDocument();

    MockWebSocket.latest?.onmessage?.(
      {
        data: JSON.stringify({
          type: "event",
          event: {
            event_id: "event-2",
            alert_id: "alert-2",
            triggered_at: "2026-04-01T16:05:00Z",
            title: "Fresh alert",
            message: "Streamed over websocket",
            severity: "critical",
            read: false
          }
        })
      } as MessageEvent
    );

    await waitFor(() => {
      expect(screen.getAllByText("Fresh alert")).toHaveLength(2);
      expect(screen.getByText("Streamed over websocket")).toBeInTheDocument();
    });

    expect(NotificationMock.mock.calls[0][0]).toBe("Fresh alert");
  });

  it("keeps the shell usable when the initial alert history request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }) as typeof fetch
    );

    renderWithProviders();

    const alertsButton = await screen.findByRole("button", { name: /Alerts/i });
    fireEvent.click(alertsButton);

    expect(await screen.findByText("Alert history is temporarily unavailable.")).toBeInTheDocument();
    expect(screen.getByText("No alert events yet.")).toBeInTheDocument();
  });
});
