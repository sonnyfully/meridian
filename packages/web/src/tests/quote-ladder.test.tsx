import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { QuoteLadder } from "@/components/terminal/quote-ladder";
import type { PaperBookSnapshot, PricingResult } from "@/types/api";

const pricing: PricingResult = {
  option: {
    underlying: {
      ticker: "TEST",
      series_ticker: "TEST",
      title: "Test market",
      current_price: 0.5,
      bid: 0.49,
      ask: 0.51,
      volume_24h: 1000,
      open_interest: 1000,
      resolution_date: "2026-06-01T16:00:00Z",
      status: "open",
      category: "economics",
    },
    option_type: "call",
    strike: 0.5,
    expiry: "2026-04-10T16:00:00Z",
    lifecycle_phase: "catalyst",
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
    theta_inverted: true,
  },
  model_used: "logit_normal",
  reference_price: 0.1,
  reference_model_used: "jump_diffusion",
  reference_price_std_error: 0.01,
  cumulative_variance: 0.1,
  implied_vol: 0.2,
  pricing_timestamp: "2026-04-01T16:00:00Z",
  validation_passed: true,
};

const book: PaperBookSnapshot = {
  underlying_ticker: "TEST",
  expiry: "2026-04-10T16:00:00Z",
  strike: 0.5,
  option_type: "call",
  mode: "continuous",
  bids: [{ price: 0.08, quantity: 4, order_count: 2 }],
  asks: [{ price: 0.1, quantity: 3, order_count: 1 }],
  model_bid: 0.07,
  model_ask: 0.09,
  model_price: 0.08,
  updated_at: "2026-04-01T16:00:00Z",
  next_auction_at: null,
  indicative_clearing_price: null,
  indicative_matched_quantity: null
};

describe("QuoteLadder", () => {
  it("renders participant depth alongside model context", () => {
    render(<QuoteLadder pricing={pricing} book={book} />);

    expect(screen.getByText("Quote Ladder")).toBeInTheDocument();
    expect(screen.getByText("Participant bids")).toBeInTheDocument();
    expect(screen.getByText("Participant asks")).toBeInTheDocument();
    expect(screen.getByText("4 qty")).toBeInTheDocument();
    expect(screen.getByText("59.0%")).toBeInTheDocument();
  });
});
