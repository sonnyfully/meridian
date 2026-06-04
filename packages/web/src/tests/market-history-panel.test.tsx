import React, { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarketHistoryPanel } from "@/components/terminal/market-history-panel";
import type { ContractHistoryResponse } from "@/types/api";

const history: ContractHistoryResponse = {
  ticker: "KXFEDDECISION-26MAY06",
  range: "1d",
  underlying: [
    { timestamp: "2026-04-01T15:00:00Z", value: 0.45 },
    { timestamp: "2026-04-01T16:00:00Z", value: 0.47 }
  ],
  atm_iv: [
    { timestamp: "2026-04-01T15:00:00Z", value: 0.62 },
    { timestamp: "2026-04-01T16:00:00Z", value: 0.66 }
  ],
  catalysts: [{ name: "FOMC", event_time: "2026-04-01T15:30:00Z", status: "upcoming" }],
  selected_option: {
    option: {
      underlying: {
        ticker: "KXFEDDECISION-26MAY06",
        series_ticker: "KXFEDDECISION",
        title: "Fed decision in May?",
        current_price: 0.47,
        bid: 0.46,
        ask: 0.48,
        volume_24h: 1000,
        open_interest: 500,
        resolution_date: "2026-05-06T18:00:00Z",
        status: "open",
        category: "macro"
      },
      option_type: "call",
      strike: 0.5,
      expiry: "2026-04-17T20:00:00Z",
      lifecycle_phase: "catalyst"
    },
    mark: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.18 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.24 }
    ],
    bid: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.17 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.23 }
    ],
    ask: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.19 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.25 }
    ],
    mid: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.18 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.24 }
    ],
    implied_vol: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.58 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.63 }
    ],
    delta: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.41 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.56 }
    ],
    gamma: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.11 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.13 }
    ],
    vega: [
      { timestamp: "2026-04-01T15:00:00Z", value: 0.09 },
      { timestamp: "2026-04-01T16:00:00Z", value: 0.12 }
    ],
    theta: [
      { timestamp: "2026-04-01T15:00:00Z", value: -0.02 },
      { timestamp: "2026-04-01T16:00:00Z", value: -0.03 }
    ]
  }
};

function Harness() {
  const [range, setRange] = useState<"1h" | "4h" | "1d" | "1w">("1d");
  return <MarketHistoryPanel history={history} range={range} onRangeChange={setRange} />;
}

describe("MarketHistoryPanel", () => {
  it("renders both series context and switches timeframe tabs", () => {
    render(<Harness />);

    expect(screen.getByText("Market History")).toBeInTheDocument();
    expect(screen.getByText(/Underlying midpoint is shown in primary blue/)).toBeInTheDocument();
    expect(screen.getByText("Price Points")).toBeInTheDocument();
    expect(screen.getByText("ATM IV Points")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Play Replay" })).toBeInTheDocument();
    expect(screen.getByText("Replay scrubber")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Selected" }));
    expect(screen.getByText(/Selected option replay tracks mark, mid, bid, ask, and Greeks/)).toBeInTheDocument();
    expect(screen.getByText("Delta / Theta / Vega")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "1W" }));
    expect(screen.getByRole("tab", { name: "1W" })).toHaveAttribute("aria-selected", "true");
  });
});
