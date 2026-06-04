import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RiskDashboard } from "@/components/risk/risk-dashboard";
import { SettingsProvider } from "@/providers/settings-provider";
import type { PaperPortfolioResponse, PaperRiskResponse, PaperRiskWhatIfResponse } from "@/types/api";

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

function buildRiskResponse(overrides: Partial<PaperRiskResponse> = {}): PaperRiskResponse {
  return {
    account_id: "paper-local",
    equity: 10000,
    cash: 9800,
    reserved_margin: 50,
    reserved_order_cash: 25,
    reserved_order_margin: 0,
    available_to_trade: 9725,
    capital_committed: 75,
    capital_utilization: 0.0075,
    aggregate_delta: 4.2,
    aggregate_gamma: 2.1,
    aggregate_vega: 1.3,
    aggregate_theta: -0.4,
    limit_usage: [
      {
        key: "portfolio_delta",
        label: "Portfolio Delta",
        current: 4.2,
        limit: 25000,
        utilization: 0.000168,
        breached: false
      }
    ],
    concentration_by_contract: [
      {
        label: "KXFEDDECISION-26MAY06|2026-04-10T20:00:00Z|call|0.5000000000",
        value: 0.64,
        limit: 0.3,
        breached: true
      }
    ],
    concentration_by_category: [
      {
        label: "macro",
        value: 1,
        limit: 0.5,
        breached: true
      }
    ],
    scenarios: [
      {
        key: "up_ten_cents",
        label: "Up 10c",
        description: "Move each held underlying 10 cents toward 1.0.",
        pnl: 21.4,
        equity: 10021.4
      },
      {
        key: "down_ten_cents",
        label: "Down 10c",
        description: "Move each held underlying 10 cents toward 0.0.",
        pnl: -14.1,
        equity: 9985.9
      },
      {
        key: "plus_two_sigma_logit",
        label: "+2σ Logit Shock",
        description: "Apply a +2σ_x shock in logit space to each held underlying.",
        pnl: 34.6,
        equity: 10034.6
      }
    ],
    warnings: [],
    updated_at: "2026-04-01T16:05:00Z",
    ...overrides
  };
}

function buildPortfolioResponse(): PaperPortfolioResponse {
  return {
    account_id: "paper-local",
    portfolio: {
      positions: [
        {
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
            delta_pnl: 1.2,
            theta_pnl: -0.1,
            vega_pnl: 0.3,
            residual_pnl: 0.05,
            attributed_through: "2026-04-01T16:05:00Z",
            baseline_underlying_mid: 0.45,
            baseline_mark_price: 0.29,
            baseline_implied_vol: 0.62,
            baseline_delta: 0.8,
            baseline_theta: -0.05,
            baseline_vega: 0.3,
            baseline_timestamp: "2026-04-01T16:05:00Z"
          }
        }
      ],
      fills: [],
      cash: 9800,
      reserved_margin: 50,
      realized_pnl: 0,
      unrealized_pnl: 20,
      aggregate_delta: 4.2,
      aggregate_gamma: 2.1,
      aggregate_vega: 1.3,
      aggregate_theta: -0.4,
      concentration_by_contract: {
        "KXFEDDECISION-26MAY06|2026-04-10T20:00:00Z|call|0.5000000000": 1
      },
      concentration_by_category: {
        macro: 1
      },
      warnings: [],
      last_updated: "2026-04-01T16:05:00Z"
    },
    day_start_equity: 9980,
    daily_pnl: 20,
    reserved_order_cash: 25,
    reserved_order_margin: 0,
    available_to_trade: 9725
  };
}

function buildWhatIfResponse(): PaperRiskWhatIfResponse {
  return {
    baseline: buildRiskResponse(),
    projected: buildRiskResponse({
      equity: 10040,
      aggregate_delta: 6.4,
      capital_utilization: 0.02
    }),
    changes: {
      equity: 40,
      unrealized_pnl: 40,
      aggregate_delta: 2.2,
      aggregate_gamma: 0.3,
      aggregate_vega: 0.2,
      aggregate_theta: -0.1,
      capital_utilization: 0.0125,
      breached_limit_keys: ["single_contract_concentration"]
    }
  };
}

describe("RiskDashboard", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders a populated risk snapshot", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/paper/risk")) {
          return new Response(JSON.stringify(buildRiskResponse()), { status: 200 });
        }
        if (url.endsWith("/paper/portfolio")) {
          return new Response(JSON.stringify(buildPortfolioResponse()), { status: 200 });
        }
        if (url.endsWith("/paper/risk/what-if")) {
          return new Response(JSON.stringify(buildWhatIfResponse()), { status: 200 });
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders(<RiskDashboard />);

    expect(await screen.findByText("Risk.")).toBeInTheDocument();
    expect(screen.getByText("Portfolio Delta")).toBeInTheDocument();
    expect(screen.getByText("Up 10c")).toBeInTheDocument();
    expect(screen.getByText("macro")).toBeInTheDocument();
    expect(screen.getByText("Manual What-If")).toBeInTheDocument();
    expect(screen.getByText("Contract Drilldown")).toBeInTheDocument();
  });

  it("renders empty-account states without concentrations", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/paper/risk")) {
          return new Response(
            JSON.stringify(
              buildRiskResponse({
                capital_committed: 0,
                capital_utilization: 0,
                concentration_by_contract: [],
                concentration_by_category: [],
                scenarios: buildRiskResponse().scenarios.map((scenario) => ({ ...scenario, pnl: 0, equity: 10000 }))
              })
            ),
            { status: 200 }
          );
        }
        if (url.endsWith("/paper/portfolio")) {
          return new Response(
            JSON.stringify({
              ...buildPortfolioResponse(),
              portfolio: { ...buildPortfolioResponse().portfolio, positions: [] }
            }),
            { status: 200 }
          );
        }
        return new Response("not found", { status: 404 });
      }) as typeof fetch
    );

    renderWithProviders(<RiskDashboard />);

    expect(await screen.findByText("Risk.")).toBeInTheDocument();
    expect(screen.getAllByText("No concentration yet.")).toHaveLength(2);
    expect(screen.getByText("Hold a position to unlock backend what-if analysis.")).toBeInTheDocument();
  });
});
