import React from "react";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePriceStream } from "@/hooks/usePriceStream";
import { SettingsProvider } from "@/providers/settings-provider";

class MockWebSocket {
  static instances = 0;

  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;

  constructor() {
    MockWebSocket.instances += 1;
    setTimeout(() => {
      this.onopen?.();
      this.onmessage?.({
        data: JSON.stringify({
          type: "error",
          ticker: "KXFAIL-26APR06",
          profile: "trading",
          message: "No valid midpoint yet"
        })
      } as MessageEvent);
    }, 0);
  }

  close() {
    this.onclose?.();
  }
}

function StreamProbe() {
  const stream = usePriceStream("KXFAIL-26APR06", "trading");
  return (
    <div>
      <span>{stream.status}</span>
      <span>{stream.error ?? "no-error"}</span>
    </div>
  );
}

describe("usePriceStream", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    MockWebSocket.instances = 0;
    window.localStorage.clear();
    vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("stops reconnecting after a server-sent fatal error", async () => {
    render(
      <SettingsProvider>
        <StreamProbe />
      </SettingsProvider>
    );

    await act(async () => {
      await vi.runOnlyPendingTimersAsync();
    });

    expect(screen.getByText("stale")).toBeInTheDocument();
    expect(screen.getByText("No valid midpoint yet")).toBeInTheDocument();
    expect(MockWebSocket.instances).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });
    expect(MockWebSocket.instances).toBe(1);
  });
});
