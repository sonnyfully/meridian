import React from "react";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OptionChainTable } from "@/components/terminal/option-chain-table";
import type { OptionChain } from "@/types/api";

function buildChain(): OptionChain {
  return {
    underlying: {
      ticker: "KXFEDDECISION-26MAY06",
      series_ticker: "KXFEDDECISION",
      title: "Fed decision in May?",
      current_price: 0.52,
      bid: 0.51,
      ask: 0.53,
      volume_24h: 1000,
      open_interest: 100,
      resolution_date: "2026-05-06T18:00:00Z",
      status: "open",
      category: "macro"
    },
    expiries: ["2026-04-10T20:00:00Z"],
    strikes: [0.4, 0.5, 0.6],
    calls: [[
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.4,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.18,
        bid: 0.17,
        ask: 0.19,
        greeks: { delta: 0.7, gamma: 0.1, vega: 0.2, theta: -0.04, rho: 0.01, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.55,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.5,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.12,
        bid: 0.11,
        ask: 0.13,
        greeks: { delta: 0.48, gamma: 0.1, vega: 0.2, theta: 0.01, rho: 0.01, theta_inverted: true },
        model_used: "logit_normal",
        reference_price: 0.121,
        reference_model_used: "jump_diffusion",
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.57,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "call",
          strike: 0.6,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.08,
        bid: 0.07,
        ask: 0.09,
        greeks: { delta: 0.31, gamma: 0.08, vega: 0.18, theta: -0.05, rho: 0.01, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.59,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      }
    ]],
    puts: [[
      {
        option: {
          underlying: {} as never,
          option_type: "put",
          strike: 0.4,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.03,
        bid: 0.02,
        ask: 0.04,
        greeks: { delta: -0.15, gamma: 0.07, vega: 0.15, theta: -0.02, rho: -0.01, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.54,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "put",
          strike: 0.5,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.05,
        bid: 0.04,
        ask: 0.06,
        greeks: { delta: -0.2, gamma: 0.08, vega: 0.14, theta: -0.03, rho: -0.01, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.55,
        pricing_timestamp: "2026-04-01T16:00:00Z",
        validation_passed: true
      },
      {
        option: {
          underlying: {} as never,
          option_type: "put",
          strike: 0.6,
          expiry: "2026-04-10T20:00:00Z",
          lifecycle_phase: "catalyst"
        },
        price: 0.1,
        bid: 0.09,
        ask: 0.11,
        greeks: { delta: -0.33, gamma: 0.09, vega: 0.18, theta: -0.05, rho: -0.01, theta_inverted: false },
        model_used: "logit_normal",
        reference_price: null,
        reference_model_used: null,
        reference_price_std_error: null,
        cumulative_variance: 0.02,
        implied_vol: 0.6,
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
}

describe("OptionChainTable", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("highlights the ATM row, renders spread bars, and styles positive theta inline", () => {
    const chain = buildChain();
    const { container } = render(
      <OptionChainTable
        chain={chain}
        selection={{ expiry: chain.expiries[0], strike: 0.5, optionType: "call" }}
        onSelect={() => undefined}
        displayMode="probability"
        emphasis="balanced"
      />
    );

    expect(container.querySelector(".expiry-table__row--atm")).toBeTruthy();
    expect(container.querySelector(".chain-cell__spread-fill")).toBeTruthy();
    expect(container.querySelector(".chain-cell__theta--positive")).toBeTruthy();
    expect(screen.getByText("Ref")).toBeInTheDocument();
  });

  it("briefly flashes a cell when bid or ask changes", () => {
    vi.useFakeTimers();
    const chain = buildChain();
    const { container, rerender } = render(
      <OptionChainTable
        chain={chain}
        selection={{ expiry: chain.expiries[0], strike: 0.5, optionType: "call" }}
        onSelect={() => undefined}
        displayMode="probability"
        emphasis="balanced"
      />
    );

    const nextChain = buildChain();
    nextChain.calls[0][1] = {
      ...nextChain.calls[0][1],
      bid: 0.12,
      ask: 0.14,
    };

    rerender(
      <OptionChainTable
        chain={nextChain}
        selection={{ expiry: nextChain.expiries[0], strike: 0.5, optionType: "call" }}
        onSelect={() => undefined}
        displayMode="probability"
        emphasis="balanced"
      />
    );

    expect(container.querySelector(".chain-cell--flash")).toBeTruthy();
    act(() => {
      vi.advanceTimersByTime(120);
    });
    expect(container.querySelector(".chain-cell--flash")).toBeFalsy();
  });
});
