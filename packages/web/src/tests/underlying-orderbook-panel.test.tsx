import React from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { UnderlyingOrderbookPanel } from "@/components/terminal/underlying-orderbook-panel";
import { SettingsProvider } from "@/providers/settings-provider";

function renderPanel() {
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
        <UnderlyingOrderbookPanel ticker="KXFEDDECISION-26MAY06" />
      </SettingsProvider>
    </QueryClientProvider>
  );
}

describe("UnderlyingOrderbookPanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders normalized Kalshi orderbook levels", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/orderbook")) {
          return new Response(
            JSON.stringify({
              ticker: "KXFEDDECISION-26MAY06",
              yes_bids: [{ price: 0.44, quantity: 125 }],
              no_bids: [{ price: 0.54, quantity: 130 }],
              best_yes_bid: 0.44,
              best_yes_ask: 0.46,
              best_no_bid: 0.54,
              best_no_ask: 0.56,
              updated_at: "2026-04-05T12:00:00Z",
              source: "kalshi"
            }),
            { status: 200 }
          );
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderPanel();

    expect(await screen.findByText("Underlying Orderbook")).toBeInTheDocument();
    expect(await screen.findByText("125")).toBeInTheDocument();
    expect(screen.getAllByText(/44/).length).toBeGreaterThan(0);
  });
});
