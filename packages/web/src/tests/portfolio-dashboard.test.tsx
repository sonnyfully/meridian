import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PortfolioDashboard } from "@/components/portfolio/portfolio-dashboard";
import { SettingsProvider } from "@/providers/settings-provider";
import type { PaperOrderResult, PaperOrdersResponse, PaperPortfolioResponse, PaperPosition, PaperRollResult } from "@/types/api";

function renderWithProviders(component: React.ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        refetchInterval: false
      }
    }
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <SettingsProvider>{component}</SettingsProvider>
    </QueryClientProvider>
  );
}

function buildPosition(overrides: Partial<PaperPosition> = {}): PaperPosition {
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
    quantity: 2,
    avg_entry_price: 0.26,
    side: "long",
    opened_at: "2026-04-01T16:00:00Z",
    mark_price: 0.29,
    last_marked_at: "2026-04-01T16:05:00Z",
    attribution: {
      delta_pnl: 1.25,
      theta_pnl: -0.2,
      vega_pnl: 0.4,
      residual_pnl: 0.05,
      attributed_through: "2026-04-01T16:05:00Z",
      baseline_underlying_mid: 0.45,
      baseline_mark_price: 0.29,
      baseline_implied_vol: 0.62,
      baseline_delta: 0.8,
      baseline_theta: -0.05,
      baseline_vega: 0.3,
      baseline_timestamp: "2026-04-01T16:05:00Z"
    },
    ...overrides
  };
}

function buildPortfolioResponse(positions: PaperPosition[]): PaperPortfolioResponse {
  return {
    account_id: "paper-local",
    portfolio: {
      positions,
      fills: [],
      cash: 10000,
      reserved_margin: 0,
      realized_pnl: 0,
      unrealized_pnl: 12,
      aggregate_delta: 4,
      aggregate_gamma: 2,
      aggregate_vega: 1,
      aggregate_theta: -0.5,
      concentration_by_contract: {},
      concentration_by_category: {},
      warnings: [],
      last_updated: "2026-04-01T16:05:00Z"
    },
    day_start_equity: 9988,
    daily_pnl: 12,
    reserved_order_cash: 0,
    reserved_order_margin: 0,
    available_to_trade: 10000
  };
}

function buildOrderResult(position: PaperPosition): PaperOrderResult {
  return {
    order: {
      order_id: "close-order-1",
      account_id: "paper-local",
      underlying_ticker: position.option.underlying.ticker,
      option_type: position.option.option_type,
      strike: position.option.strike,
      expiry: position.option.expiry,
      side: "sell",
      order_type: "market",
      time_in_force: "gtc",
      limit_price: null,
      expires_at: null,
      quantity: position.quantity,
      filled_quantity: position.quantity,
      remaining_quantity: 0,
      status: "filled",
      status_reason: null,
      roll_id: null,
      roll_leg: null,
      created_at: "2026-04-01T16:06:00Z",
      updated_at: "2026-04-01T16:06:00Z"
    },
    portfolio: {
      positions: [],
      fills: [],
      cash: 10000 + position.quantity * position.mark_price!,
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
      last_updated: "2026-04-01T16:06:00Z"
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
  };
}

function buildRollResult(position: PaperPosition): PaperRollResult {
  return {
    roll_id: "roll-1",
    status: "completed",
    close_result: buildOrderResult(position),
    open_result: {
      ...buildOrderResult(position),
      order: {
        ...buildOrderResult(position).order,
        order_id: "open-order-1",
        expiry: "2026-04-17T20:00:00Z",
        side: "buy",
        roll_id: "roll-1",
        roll_leg: "open"
      }
    },
    message: "Roll completed."
  };
}

describe("PortfolioDashboard", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("opens a close modal with a prefilled market close request", async () => {
    const position = buildPosition();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/paper/portfolio")) {
        return new Response(JSON.stringify(buildPortfolioResponse([position])), { status: 200 });
      }
      if (url.endsWith("/paper/orders") && (!init?.method || init.method === "GET")) {
        const payload: PaperOrdersResponse = {
          working_orders: [],
          recent_orders: [],
          reserved_order_cash: 0,
          reserved_order_margin: 0,
          available_to_trade: 10000
        };
        return new Response(JSON.stringify(payload), { status: 200 });
      }
      if (url.endsWith("/paper/orders") && init?.method === "POST") {
        return new Response(JSON.stringify(buildOrderResult(position)), { status: 200 });
      }
      return new Response("not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock as typeof fetch);

    renderWithProviders(<PortfolioDashboard />);

    expect(await screen.findByText("Portfolio.")).toBeInTheDocument();
    expect(screen.getByText("+0.06")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    expect(screen.getByRole("dialog", { name: "Close Position" })).toBeInTheDocument();
    expect(screen.getByText("SELL")).toBeInTheDocument();
    expect(screen.getByText("CALL 50c")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Submit Close" }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(([, request]) => request?.method === "POST");
      expect(postCall).toBeDefined();
      const body = JSON.parse(String((postCall?.[1] as RequestInit).body));
      expect(body).toEqual({
        underlying_ticker: "KXFEDDECISION-26MAY06",
        option_type: "call",
        strike: 0.5,
        expiry: "2026-04-10T20:00:00Z",
        side: "sell",
        quantity: 2,
        profile: "trading",
        order_type: "market",
        limit_price: null,
        time_in_force: "gtc",
        expires_at: null
      });
    });
  });

  it("flattens sequentially and stops on the first failed close", async () => {
    const first = buildPosition();
    const second = buildPosition({
      option: {
        ...first.option,
        underlying: {
          ...first.option.underlying,
          ticker: "KXCPI-26MAY13",
          series_ticker: "KXCPI",
          title: "CPI release in May?"
        },
        option_type: "call",
        strike: 0.35,
        expiry: "2026-04-15T20:00:00Z"
      },
      quantity: 1
    });
    let positions = [first, second];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/paper/portfolio")) {
        return new Response(JSON.stringify(buildPortfolioResponse(positions)), { status: 200 });
      }
      if (url.endsWith("/paper/orders") && (!init?.method || init.method === "GET")) {
        const payload: PaperOrdersResponse = {
          working_orders: [],
          recent_orders: [],
          reserved_order_cash: 0,
          reserved_order_margin: 0,
          available_to_trade: 10000
        };
        return new Response(JSON.stringify(payload), { status: 200 });
      }
      if (url.endsWith("/paper/orders") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        if (body.underlying_ticker === first.option.underlying.ticker) {
          positions = [second];
          return new Response(JSON.stringify(buildOrderResult(first)), { status: 200 });
        }
        return new Response(JSON.stringify({ detail: "Portfolio delta limit exceeded." }), { status: 409 });
      }
      return new Response("not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock as typeof fetch);

    renderWithProviders(<PortfolioDashboard />);

    expect(await screen.findByText("Portfolio.")).toBeInTheDocument();
    expect(await screen.findByText("2 open positions")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Flatten All" }));

    expect(await screen.findByText(/Closed 1 position before stopping\./)).toBeInTheDocument();
    expect(screen.getByText(/Failed on SELL CALL 35c x1: Portfolio delta limit exceeded\./)).toBeInTheDocument();

    const postBodies = fetchMock.mock.calls
      .filter(([, request]) => request?.method === "POST")
      .map(([, request]) => JSON.parse(String((request as RequestInit).body)));
    expect(postBodies).toHaveLength(2);
    expect(postBodies[0].underlying_ticker).toBe("KXFEDDECISION-26MAY06");
    expect(postBodies[1].underlying_ticker).toBe("KXCPI-26MAY13");
  });

  it("submits a market roll with a target expiry and shows the attribution row", async () => {
    const position = buildPosition();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/paper/portfolio")) {
        return new Response(JSON.stringify(buildPortfolioResponse([position])), { status: 200 });
      }
      if (url.endsWith("/paper/orders") && (!init?.method || init.method === "GET")) {
        const payload: PaperOrdersResponse = {
          working_orders: [],
          recent_orders: [],
          reserved_order_cash: 0,
          reserved_order_margin: 0,
          available_to_trade: 10000
        };
        return new Response(JSON.stringify(payload), { status: 200 });
      }
      if (url.includes("/contracts/KXFEDDECISION-26MAY06/options")) {
        return new Response(
          JSON.stringify({
            expiries: ["2026-04-10T20:00:00Z", "2026-04-17T20:00:00Z"]
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/paper/rolls") && init?.method === "POST") {
        return new Response(JSON.stringify(buildRollResult(position)), { status: 200 });
      }
      return new Response("not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock as typeof fetch);

    renderWithProviders(<PortfolioDashboard />);

    expect(await screen.findByText(/Entry 26c · Δ \+1\.25 · Θ -0\.20 · V \+0\.40 · R \+0\.05/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Roll" }));
    const dialog = screen.getByRole("dialog", { name: "Roll Position" });
    expect(dialog).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Submit Roll" })).not.toBeDisabled();
    });
    fireEvent.change(within(dialog).getAllByRole("combobox")[1], { target: { value: "2026-04-17T20:00:00Z" } });

    fireEvent.click(screen.getByRole("button", { name: "Submit Roll" }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(([input, request]) =>
        String(input).endsWith("/paper/rolls") && request?.method === "POST"
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(String((postCall?.[1] as RequestInit).body));
      expect(body).toEqual({
        underlying_ticker: "KXFEDDECISION-26MAY06",
        option_type: "call",
        strike: 0.5,
        expiry: "2026-04-10T20:00:00Z",
        target_expiry: "2026-04-17T20:00:00Z",
        quantity: 2,
        profile: "trading",
        order_type: "market"
      });
    });

    expect(await screen.findByText(/Rolled CALL 50c x2 into/)).toBeInTheDocument();
  });
});
