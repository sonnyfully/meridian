import { describe, expect, it } from "vitest";

import { defaultSelection, findPricing } from "@/lib/option-helpers";
import type { OptionChain } from "@/types/api";

const chain: OptionChain = {
  underlying: {
    ticker: "TEST-1",
    series_ticker: "TEST",
    title: "Test contract",
    current_price: 0.52,
    bid: 0.51,
    ask: 0.53,
    volume_24h: 1000,
    open_interest: 2000,
    resolution_date: "2026-06-01T16:00:00Z",
    status: "open",
    category: "economics"
  },
  expiries: ["2026-05-01T16:00:00Z"],
  strikes: [0.4, 0.5, 0.6],
  calls: [
    [
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.4,
          expiry: "2026-05-01T16:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.1,
        bid: 0.09,
        ask: 0.11,
        greeks: { delta: 0.4, gamma: 0.1, vega: 0.2, theta: -0.1, rho: 0, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.1,
        implied_vol: 0.2,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.5,
          expiry: "2026-05-01T16:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.08,
        bid: 0.07,
        ask: 0.09,
        greeks: { delta: 0.5, gamma: 0.1, vega: 0.2, theta: 0.01, rho: 0, theta_inverted: true },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.1,
        implied_vol: 0.2,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.6,
          expiry: "2026-05-01T16:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.05,
        bid: 0.04,
        ask: 0.06,
        greeks: { delta: 0.3, gamma: 0.1, vega: 0.2, theta: -0.08, rho: 0, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.1,
        implied_vol: 0.2,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      }
    ]
  ],
  puts: [[
    {
      option: {
        underlying: {} as never,
        option_type: "put",
        strike: 0.4,
        expiry: "2026-05-01T16:00:00Z",
        lifecycle_phase: "catalyst"
      },
      price: 0.02,
      bid: 0.01,
      ask: 0.03,
      greeks: { delta: -0.1, gamma: 0.1, vega: 0.2, theta: -0.04, rho: 0, theta_inverted: false },
      model_used: "logit_normal",
      reference_price: null,
      reference_model_used: null,
      reference_price_std_error: null,
      cumulative_variance: 0.1,
      implied_vol: 0.2,
      pricing_timestamp: "2026-04-01T16:00:00Z",
      validation_passed: true
    },
    {
      option: {
        underlying: {} as never,
        option_type: "put",
        strike: 0.5,
        expiry: "2026-05-01T16:00:00Z",
        lifecycle_phase: "catalyst"
      },
      price: 0.03,
      bid: 0.02,
      ask: 0.04,
      greeks: { delta: -0.2, gamma: 0.1, vega: 0.2, theta: -0.04, rho: 0, theta_inverted: false },
      model_used: "logit_normal",
      reference_price: null,
      reference_model_used: null,
      reference_price_std_error: null,
      cumulative_variance: 0.1,
      implied_vol: 0.2,
      pricing_timestamp: "2026-04-01T16:00:00Z",
      validation_passed: true
    },
    {
      option: {
        underlying: {} as never,
        option_type: "put",
        strike: 0.6,
        expiry: "2026-05-01T16:00:00Z",
        lifecycle_phase: "catalyst"
      },
      price: 0.07,
      bid: 0.06,
      ask: 0.08,
      greeks: { delta: -0.3, gamma: 0.1, vega: 0.2, theta: -0.04, rho: 0, theta_inverted: false },
      model_used: "logit_normal",
      reference_price: null,
      reference_model_used: null,
      reference_price_std_error: null,
      cumulative_variance: 0.1,
      implied_vol: 0.2,
      pricing_timestamp: "2026-04-01T16:00:00Z",
      validation_passed: true
    }
  ]],
  vol_surface: {
    underlying_price: 0.52,
    strikes: [0.4, 0.5, 0.6],
    taus: [0.1],
    base_sigma_x: 0.2,
    implied_vols: [[0.2, 0.21, 0.23]],
    cumulative_variances: [[0.1, 0.1, 0.1]],
    butterfly_ok: true,
    calendar_ok: true
  },
  events_in_range: [],
  generated_at: "2026-04-01T16:00:00Z"
};

describe("option helpers", () => {
  it("chooses the nearest strike by default", () => {
    expect(defaultSelection(chain).strike).toBe(0.5);
  });

  it("finds the selected pricing cell", () => {
    const pricing = findPricing(chain, {
      expiry: chain.expiries[0],
      strike: 0.5,
      optionType: "call"
    });
    expect(pricing?.price).toBe(0.08);
  });
});
