import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { WorkingOrdersPanel } from "@/components/paper/working-orders-panel";
import { SettingsProvider } from "@/providers/settings-provider";
import type { PaperOrdersResponse } from "@/types/api";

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

const sampleOrders: PaperOrdersResponse = {
  working_orders: [
    {
      order_id: "order-1",
      account_id: "paper-local",
      underlying_ticker: "KXFEDDECISION-26MAY06",
      option_type: "call",
      strike: 0.5,
      expiry: "2026-04-10T20:00:00Z",
      side: "buy",
      order_type: "limit",
      time_in_force: "gtc",
      limit_price: 0.24,
      expires_at: null,
      quantity: 3,
      filled_quantity: 0,
      remaining_quantity: 3,
      status: "working",
      status_reason: null,
      roll_id: null,
      roll_leg: null,
      created_at: "2026-04-01T16:00:00Z",
      updated_at: "2026-04-01T16:05:00Z"
    }
  ],
  recent_orders: [],
  reserved_order_cash: 0.72,
  reserved_order_margin: 0,
  available_to_trade: 9999.28
};

describe("WorkingOrdersPanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders working orders and hold summary", () => {
    renderWithProviders(<WorkingOrdersPanel orders={sampleOrders} />);

    expect(screen.getByText("BUY CALL 50c")).toBeInTheDocument();
    expect(screen.getByText(/KXFEDDECISION-26MAY06 · Qty 3 · Limit 24c/)).toBeInTheDocument();
    expect(screen.getByText("0.7 held")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Modify" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });
});
