import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GreeksPanel } from "@/components/terminal/greeks-panel";
import type { PricingResult } from "@/types/api";

const pricing: PricingResult = {
  option: {
    underlying: {
      ticker: "TEST",
      series_ticker: "TEST",
      title: "Test",
      current_price: 0.5,
      bid: 0.49,
      ask: 0.51,
      volume_24h: 1000,
      open_interest: 1000,
      resolution_date: "2026-06-01T16:00:00Z",
      status: "open",
      category: "economics"
    },
    option_type: "call",
    strike: 0.5,
    expiry: "2026-05-01T16:00:00Z",
    lifecycle_phase: "catalyst"
  },
  price: 0.08,
  bid: 0.07,
  ask: 0.09,
  greeks: {
    delta: 0.5,
    gamma: 0.1,
    vega: 0.2,
    theta: 0.01,
    rho: 0,
    theta_inverted: true
  },
  model_used: "logit_normal",
  reference_price: null,
  reference_model_used: null,
  reference_price_std_error: null,
  cumulative_variance: 0.1,
  implied_vol: 0.2,
  pricing_timestamp: "2026-04-01T16:00:00Z",
  validation_passed: true
};

describe("GreeksPanel", () => {
  it("renders the theta inversion treatment", () => {
    const { container } = render(<GreeksPanel pricing={pricing} />);
    expect(screen.getByText("Theta")).toBeInTheDocument();
    expect(screen.getByText(/\+0\.010/)).toBeInTheDocument();
    expect(container.querySelector(".theta-inversion")).toBeTruthy();
  });
});
