import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ExpiryStrip } from "@/components/terminal/expiry-strip";
import type { OptionChain } from "@/types/api";

const chain: OptionChain = {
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
  expiries: ["2026-04-10T16:00:00Z", "2026-04-17T16:00:00Z"],
  strikes: [0.5],
  calls: [
    [
      {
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
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.1,
        implied_vol: 0.2,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true,
      },
    ],
    [
      {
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
          expiry: "2026-04-17T16:00:00Z",
          lifecycle_phase: "early",
        },
        price: 0.1,
        bid: 0.09,
        ask: 0.11,
        greeks: {
          delta: 0.55,
          gamma: 0.12,
          vega: 0.24,
          theta: -0.01,
          rho: 0,
          theta_inverted: false,
        },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.14,
        implied_vol: 0.24,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true,
      },
    ],
  ],
  puts: [
    [
      {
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
          option_type: "put",
          strike: 0.5,
          expiry: "2026-04-10T16:00:00Z",
          lifecycle_phase: "catalyst",
        },
        price: 0.06,
        bid: 0.05,
        ask: 0.07,
        greeks: {
          delta: -0.5,
          gamma: 0.1,
          vega: 0.2,
          theta: -0.01,
          rho: 0,
          theta_inverted: false,
        },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.1,
        implied_vol: 0.2,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true,
      },
    ],
    [
      {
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
          option_type: "put",
          strike: 0.5,
          expiry: "2026-04-17T16:00:00Z",
          lifecycle_phase: "early",
        },
        price: 0.07,
        bid: 0.06,
        ask: 0.08,
        greeks: {
          delta: -0.45,
          gamma: 0.09,
          vega: 0.19,
          theta: -0.01,
          rho: 0,
          theta_inverted: false,
        },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.14,
        implied_vol: 0.24,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true,
      },
    ],
  ],
  vol_surface: {
    underlying_price: 0.5,
    strikes: [0.5],
    taus: [0.03, 0.08],
    base_sigma_x: 0.8,
    implied_vols: [[0.2], [0.24]],
    cumulative_variances: [[0.1], [0.14]],
    butterfly_ok: true,
    calendar_ok: true,
  },
  events_in_range: [],
  generated_at: "2026-04-01T16:00:00Z",
};

describe("ExpiryStrip", () => {
  it("lets the user switch expiries directly from the strip", () => {
    const onSelectExpiry = vi.fn();

    render(
      <ExpiryStrip
        chain={chain}
        selection={{ expiry: chain.expiries[0], strike: 0.5, optionType: "call" }}
        onSelectExpiry={onSelectExpiry}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /apr 17/i }));
    expect(onSelectExpiry).toHaveBeenCalledWith("2026-04-17T16:00:00Z");
  });
});
