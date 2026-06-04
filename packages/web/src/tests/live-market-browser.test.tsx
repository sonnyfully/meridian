import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LiveMarketBrowser } from "@/components/markets/live-market-browser";
import { SettingsProvider } from "@/providers/settings-provider";

function renderBrowser(includeUnsupported = false) {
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
        <LiveMarketBrowser includeUnsupported={includeUnsupported} />
      </SettingsProvider>
    </QueryClientProvider>
  );
}

describe("LiveMarketBrowser", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("hides unavailable browse results by default", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/contracts/browse")) {
          const parsedUrl = new URL(url);
          const includeUnsupported = parsedUrl.searchParams.get("include_unsupported") === "true";
          return new Response(
            JSON.stringify({
              markets: includeUnsupported
                ? [
                    {
                      ticker: "KXFEDDECISION-26MAY06",
                      series_ticker: "KXFEDDECISION",
                      title: "Fed decision in May?",
                      current_price: 0.45,
                      bid: 0.44,
                      ask: 0.46,
                      volume_24h: 12345,
                      open_interest: 678,
                      resolution_date: "2026-05-06T18:00:00Z",
                      status: "open",
                      category: "economics",
                      terminal_supported: true,
                      terminal_reason: null
                    },
                    {
                      ticker: "KXLONG-26APR06",
                      series_ticker: "KXLONG",
                      title:
                        "Very long Kalshi contract name that should clamp instead of crushing the entire browser grid layout",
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
                    }
                  ]
                : [
                    {
                      ticker: "KXFEDDECISION-26MAY06",
                      series_ticker: "KXFEDDECISION",
                      title: "Fed decision in May?",
                      current_price: 0.45,
                      bid: 0.44,
                      ask: 0.46,
                      volume_24h: 12345,
                      open_interest: 678,
                      resolution_date: "2026-05-06T18:00:00Z",
                      status: "open",
                      category: "economics",
                      terminal_supported: true,
                      terminal_reason: null
                    }
                  ],
              cursor: null
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/contracts/status")) {
          return new Response(
            JSON.stringify({
              enabled: false,
              auth_configured: false,
              rest_base_url: "https://example.test",
              websocket_url: null,
              websocket_connected: false,
              subscribed_tickers: [],
              subscribed_orderbook_tickers: [],
              last_message_at: null,
              last_error: null
            }),
            { status: 200 }
          );
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderBrowser();

    expect(await screen.findByText("Live Kalshi Browser")).toBeInTheDocument();
    expect(await screen.findByText("Fed decision in May?")).toBeInTheDocument();
    expect(screen.getByText("KXFEDDECISION-26MAY06")).toBeInTheDocument();
    expect(screen.queryByText("Unavailable")).not.toBeInTheDocument();
    expect(screen.queryByText("No valid midpoint yet")).not.toBeInTheDocument();
  });

  it("can request unsupported browse results explicitly", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/contracts/browse")) {
        const parsedUrl = new URL(url);
        const includeUnsupported = parsedUrl.searchParams.get("include_unsupported") === "true";
        return new Response(
          JSON.stringify({
            markets: includeUnsupported
              ? [
                  {
                    ticker: "KXFEDDECISION-26MAY06",
                    series_ticker: "KXFEDDECISION",
                    title: "Fed decision in May?",
                    current_price: 0.45,
                    bid: 0.44,
                    ask: 0.46,
                    volume_24h: 12345,
                    open_interest: 678,
                    resolution_date: "2026-05-06T18:00:00Z",
                    status: "open",
                    category: "economics",
                    terminal_supported: true,
                    terminal_reason: null
                  },
                  {
                    ticker: "KXLONG-26APR06",
                    series_ticker: "KXLONG",
                    title:
                      "Very long Kalshi contract name that should clamp instead of crushing the entire browser grid layout",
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
                  }
                ]
              : [],
            cursor: null
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/contracts/status")) {
        return new Response(
          JSON.stringify({
            enabled: false,
            auth_configured: false,
            rest_base_url: "https://example.test",
            websocket_url: null,
            websocket_connected: false,
            subscribed_tickers: [],
            subscribed_orderbook_tickers: [],
            last_message_at: null,
            last_error: null
          }),
          { status: 200 }
        );
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;
    vi.stubGlobal("fetch", fetchMock);

    renderBrowser(true);

    expect(await screen.findByText("Live Kalshi Browser")).toBeInTheDocument();
    expect(await screen.findByText("Fed decision in May?")).toBeInTheDocument();
    expect(await screen.findByText("No valid midpoint yet")).toBeInTheDocument();
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);

    const longTitle = screen.getByTitle(
      "Very long Kalshi contract name that should clamp instead of crushing the entire browser grid layout"
    );
    expect(longTitle).toHaveClass("market-browser-card__title");
    expect(longTitle.closest("section")).toHaveClass("market-card");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("include_unsupported=true"),
      expect.any(Object)
    );
  });
});
