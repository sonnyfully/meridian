import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarketOverview } from "@/components/markets/market-overview";
import type { Contract } from "@/types/api";

const contracts: Contract[] = [
  {
    ticker: "KXFEDDECISION-26MAY07",
    series_ticker: "KXFEDDECISION",
    title: "Will the Federal Reserve hold rates at the next meeting?",
    current_price: 0.57,
    bid: 0.55,
    ask: 0.59,
    volume_24h: 18450,
    open_interest: 2330,
    resolution_date: "2026-05-07T18:00:00Z",
    status: "open",
    category: "economics",
    terminal_supported: true,
    terminal_reason: null,
  },
  {
    ticker: "KXCPI-26APR16",
    series_ticker: "KXCPI",
    title: "Will CPI print above consensus this release?",
    current_price: 0.41,
    bid: 0.39,
    ask: 0.43,
    volume_24h: 11200,
    open_interest: 1475,
    resolution_date: "2026-04-16T13:30:00Z",
    status: "open",
    category: "economics",
    terminal_supported: true,
    terminal_reason: null,
  },
];

describe("MarketOverview", () => {
  it("renders radar metrics and the leading contract", () => {
    render(<MarketOverview contracts={contracts} />);

    expect(screen.getByText("Market radar")).toBeInTheDocument();
    expect(screen.getByText("Average probability")).toBeInTheDocument();
    expect(screen.getAllByText("FEDDECISION")).toHaveLength(2);
    expect(screen.getByText("57.0% implied probability")).toBeInTheDocument();
  });
});
