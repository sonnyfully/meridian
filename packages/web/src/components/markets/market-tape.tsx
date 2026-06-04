"use client";

import Link from "next/link";

import { cn } from "@/lib/cn";
import { formatCompactNumber, formatMarketTicker, formatProbability } from "@/lib/format";
import type { Contract } from "@/types/api";

export function MarketTape({
  contracts,
  activeTicker,
}: {
  contracts: Contract[];
  activeTicker?: string;
}) {
  return (
    <section className="market-tape" aria-label="Tracked market tape">
      {contracts.map((contract) => (
        <Link
          key={contract.ticker}
          href={`/markets/${contract.ticker}`}
          className={cn("market-tape__item", contract.ticker === activeTicker && "market-tape__item--active")}
        >
          <span className="market-tape__ticker">{formatMarketTicker(contract.series_ticker)}</span>
          <strong className="market-tape__price">{formatProbability(contract.current_price)}</strong>
          <span className="market-tape__meta">
            {formatProbability(contract.ask - contract.bid, "cents")} spread
          </span>
          <span className="market-tape__meta">{formatCompactNumber(contract.volume_24h)} vol</span>
        </Link>
      ))}
    </section>
  );
}
