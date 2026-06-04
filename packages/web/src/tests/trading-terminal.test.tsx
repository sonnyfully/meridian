import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TradingTerminal } from "@/components/terminal/trading-terminal";
import { SettingsProvider } from "@/providers/settings-provider";

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    replace: vi.fn()
  }),
  useSearchParams: () => ({
    get: () => null,
    toString: () => ""
  })
}));

function renderTerminal() {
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
        <TradingTerminal ticker="KXUNSUPPORTED-26APR06" />
      </SettingsProvider>
    </QueryClientProvider>
  );
}

describe("TradingTerminal", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders a specific unsupported-market message without opening a websocket", async () => {
    const websocketSpy = vi.fn();
    vi.stubGlobal(
      "WebSocket",
      class {
        onopen: (() => void) | null = null;
        onmessage: ((event: MessageEvent) => void) | null = null;
        onerror: (() => void) | null = null;
        onclose: (() => void) | null = null;

        constructor() {
          websocketSpy();
        }

        close() {}
      } as typeof WebSocket
    );

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/contracts/KXUNSUPPORTED-26APR06")) {
          return new Response(
            JSON.stringify({
              ticker: "KXUNSUPPORTED-26APR06",
              series_ticker: "KXUNSUPPORTED",
              title: "Unsupported contract",
              current_price: 0,
              bid: 0,
              ask: 0,
              volume_24h: 0,
              open_interest: 0,
              resolution_date: "2026-04-06T18:00:00Z",
              status: "open",
              category: "sports",
              terminal_supported: false,
              terminal_reason: "No valid midpoint yet"
            }),
            { status: 200 }
          );
        }
        if (url.includes("/contracts/KXUNSUPPORTED-26APR06/options")) {
          return new Response(JSON.stringify({ detail: "No valid midpoint yet" }), { status: 404 });
        }
        if (url.endsWith("/contracts")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.endsWith("/contracts/KXUNSUPPORTED-26APR06/events")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.endsWith("/paper/portfolio")) {
          return new Response(
            JSON.stringify({
              account_id: "paper-local",
              portfolio: {
                positions: [],
                fills: [],
                cash: 10000,
                reserved_margin: 0,
                realized_pnl: 0,
                unrealized_pnl: 0,
                aggregate_delta: 0,
                aggregate_gamma: 0,
                aggregate_vega: 0,
                aggregate_theta: 0,
                concentration_by_contract: {},
                concentration_by_category: {},
                warnings: [],
                last_updated: "2026-04-01T16:00:00Z"
              },
              day_start_equity: 10000,
              daily_pnl: 0,
              reserved_order_cash: 0,
              reserved_order_margin: 0,
              available_to_trade: 10000
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/paper/orders")) {
          return new Response(
            JSON.stringify({
              working_orders: [],
              recent_orders: [],
              reserved_order_cash: 0,
              reserved_order_margin: 0
            }),
            { status: 200 }
          );
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderTerminal();

    expect(await screen.findByText("Unsupported contract")).toBeInTheDocument();
    expect(screen.getByText("Meridian cannot price this contract in the options terminal yet.")).toBeInTheDocument();
    expect(screen.getByText("No valid midpoint yet")).toBeInTheDocument();
    expect(screen.getByText("Back to markets")).toBeInTheDocument();
    expect(websocketSpy).not.toHaveBeenCalled();
  });
});
