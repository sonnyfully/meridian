import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OrderTicket } from "@/components/terminal/order-ticket";
import { SettingsProvider } from "@/providers/settings-provider";
import type { PaperBookSnapshot, PricingResult } from "@/types/api";

function renderWithProviders(component: React.ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <SettingsProvider>{component}</SettingsProvider>
    </QueryClientProvider>
  );
}

function pricingResult(): PricingResult {
  return {
    option: {
      underlying: {
        ticker: "KXFEDDECISION-26MAY06",
        series_ticker: "KXFEDDECISION",
        title: "Fed decision in May?",
        current_price: 0.45,
        bid: 0.44,
        ask: 0.46,
        volume_24h: 1000,
        open_interest: 100,
        resolution_date: "2026-05-06T18:00:00Z",
        status: "open",
        category: "macro"
      },
      option_type: "call",
      strike: 0.5,
      expiry: "2026-04-10T20:00:00Z",
      lifecycle_phase: "catalyst"
    },
    price: 0.25,
    bid: 0.24,
    ask: 0.26,
    greeks: {
      delta: 0.2,
      gamma: 0.1,
      vega: 0.05,
      theta: -0.01,
      rho: 0,
      theta_inverted: false
    },
    model_used: "logit_normal",
    reference_price: null,
    reference_model_used: null,
    reference_price_std_error: null,
    cumulative_variance: 0.02,
    implied_vol: 0.7,
    pricing_timestamp: "2026-04-01T16:00:00Z",
    validation_passed: true
  };
}

function continuousBook(): PaperBookSnapshot {
  return {
    underlying_ticker: "KXFEDDECISION-26MAY06",
    expiry: "2026-04-10T20:00:00Z",
    strike: 0.5,
    option_type: "call",
    mode: "continuous",
    bids: [{ price: 0.24, quantity: 2, order_count: 1 }],
    asks: [{ price: 0.29, quantity: 3, order_count: 2 }],
    model_bid: 0.24,
    model_ask: 0.26,
    model_price: 0.25,
    updated_at: "2026-04-01T16:00:00Z",
    next_auction_at: null,
    indicative_clearing_price: null,
    indicative_matched_quantity: null
  };
}

function batchBook(): PaperBookSnapshot {
  return {
    ...continuousBook(),
    mode: "batch",
    next_auction_at: "2026-04-01T16:15:00Z",
    indicative_clearing_price: 0.27,
    indicative_matched_quantity: 4
  };
}

describe("OrderTicket", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("submits market orders with the default quantity and gtc settings", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          order: {
            order_id: "order-1",
            account_id: "paper-local",
            underlying_ticker: "KXFEDDECISION-26MAY06",
            option_type: "call",
            strike: 0.5,
            expiry: "2026-04-10T20:00:00Z",
            side: "buy",
            order_type: "market",
            time_in_force: "gtc",
            limit_price: null,
            expires_at: null,
            quantity: 10000,
            filled_quantity: 10000,
            remaining_quantity: 0,
            status: "filled",
            status_reason: null,
            roll_id: null,
            roll_leg: null,
            created_at: "2026-04-01T16:00:00Z",
            updated_at: "2026-04-01T16:00:00Z"
          },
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
          pre_trade_checks: { passed: true, issues: [] },
          post_trade_checks: { passed: true, issues: [] },
          circuit_breaker_state: {
            level: null,
            halt_trading: false,
            halt_minutes: 0,
            widen_spreads: false,
            halt_quoting: false,
            messages: []
          },
          fill_applied: false,
          warnings: []
        }),
        { status: 200 }
      )
    );
    vi.stubGlobal("fetch", fetchMock as typeof fetch);

    renderWithProviders(
      <OrderTicket pricing={pricingResult()} book={continuousBook()} profile="trading" ticker="KXFEDDECISION-26MAY06" />
    );

    expect(screen.getByText("Estimated premium")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sweep Market" })).toHaveClass("ui-button--full");

    fireEvent.click(screen.getByRole("button", { name: "Sweep Market" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const request = fetchMock.mock.calls[0];
    const body = JSON.parse(String((request[1] as RequestInit).body));
    expect(body).toEqual({
      underlying_ticker: "KXFEDDECISION-26MAY06",
      option_type: "call",
      strike: 0.5,
      expiry: "2026-04-10T20:00:00Z",
      side: "buy",
      quantity: 10000,
      profile: "trading",
      order_type: "market",
      limit_price: null,
      time_in_force: "gtc",
      expires_at: null
    });
  });

  it("submits market orders with a null limit price", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          order: {
            order_id: "order-2",
            account_id: "paper-local",
            underlying_ticker: "KXFEDDECISION-26MAY06",
            option_type: "call",
            strike: 0.5,
            expiry: "2026-04-10T20:00:00Z",
            side: "sell",
            order_type: "market",
            time_in_force: "gtd",
            limit_price: null,
            expires_at: "2026-04-01T18:00:00.000Z",
            quantity: 1,
            filled_quantity: 1,
            remaining_quantity: 0,
            status: "filled",
            status_reason: null,
            roll_id: null,
            roll_leg: null,
            created_at: "2026-04-01T16:00:00Z",
            updated_at: "2026-04-01T16:00:00Z"
          },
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
          pre_trade_checks: { passed: true, issues: [] },
          post_trade_checks: { passed: true, issues: [] },
          circuit_breaker_state: {
            level: null,
            halt_trading: false,
            halt_minutes: 0,
            widen_spreads: false,
            halt_quoting: false,
            messages: []
          },
          fill_applied: true,
          warnings: []
        }),
        { status: 200 }
      )
    );
    vi.stubGlobal("fetch", fetchMock as typeof fetch);

    renderWithProviders(
      <OrderTicket pricing={pricingResult()} book={continuousBook()} profile="trading" ticker="KXFEDDECISION-26MAY06" />
    );

    fireEvent.click(screen.getByRole("tab", { name: "Sell" }));
    fireEvent.change(screen.getByLabelText("Order Type"), { target: { value: "market" } });
    fireEvent.change(screen.getByLabelText("Time In Force"), { target: { value: "gtd" } });
    fireEvent.change(screen.getByLabelText("Expire At"), { target: { value: "2026-04-01T14:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Sweep Market" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const body = JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body));
    expect(body.order_type).toBe("market");
    expect(body.limit_price).toBeNull();
    expect(body.time_in_force).toBe("gtd");
    expect(body.expires_at).toBe(new Date("2026-04-01T14:00").toISOString());
    expect(body.side).toBe("sell");
  });

  it("locks batch-mode tickets to priced orders and updates the CTA", () => {
    renderWithProviders(<OrderTicket pricing={pricingResult()} book={batchBook()} profile="trading" ticker="KXFEDDECISION-26MAY06" />);

    expect(screen.getByRole("button", { name: "Join Auction Book" })).toBeInTheDocument();
    expect(screen.getByText("Batch books only accept priced limit orders.")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Market" })).toBeDisabled();
  });
});
