"use client";

import { formatCompactNumber, formatMarketTicker, formatProbability } from "@/lib/format";
import type { Contract } from "@/types/api";
import { Metric, Panel } from "@/components/ui/primitives";

function average(values: number[]): number {
  if (values.length === 0) {
    return 0;
  }
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

export function MarketOverview({ contracts }: { contracts: Contract[] }) {
  const averageProbability = average(contracts.map((contract) => contract.current_price));
  const totalVolume = contracts.reduce((sum, contract) => sum + contract.volume_24h, 0);
  const widestSpread = contracts.reduce(
    (current, contract) => Math.max(current, contract.ask - contract.bid),
    0,
  );
  const leader =
    contracts.reduce<Contract | null>((best, contract) => {
      if (best === null || contract.current_price > best.current_price) {
        return contract;
      }
      return best;
    }, null) ?? contracts[0];

  return (
    <>
      <section className="summary-grid">
        <Metric
          label="Average probability"
          value={formatProbability(averageProbability)}
          change={`${contracts.length} tracked markets`}
          tone="accent"
        />
        <Metric
          label="24h flow"
          value={formatCompactNumber(totalVolume)}
          change="Aggregate tracked volume"
          tone="positive"
        />
        <Metric
          label="Widest spread"
          value={formatProbability(widestSpread, "cents")}
          change="Best proxy for execution friction"
        />
        <Metric
          label="Leader"
          value={leader ? formatMarketTicker(leader.series_ticker) : "None"}
          change={leader ? `${formatProbability(leader.current_price)} implied probability` : "No leader"}
        />
      </section>

      <section className="summary-grid">
        <Panel
          className="market-overview"
          eyebrow="Watchlist"
          title="Market radar"
          aside={<span className="market-overview__legend">0% 50% 100%</span>}
        >
          <div className="market-overview__rows">
            {contracts.map((contract) => (
              <div key={contract.ticker} className="market-overview__row">
                <div>
                  <div className="market-overview__ticker">{formatMarketTicker(contract.series_ticker)}</div>
                  <div className="market-overview__title">{contract.title}</div>
                </div>
                <div className="market-overview__track">
                  <div className="market-overview__track-fill" style={{ width: `${contract.current_price * 100}%` }} />
                  <span className="market-overview__marker market-overview__marker--bid" style={{ left: `${contract.bid * 100}%` }} />
                  <span className="market-overview__marker market-overview__marker--ask" style={{ left: `${contract.ask * 100}%` }} />
                </div>
                <div className="market-overview__price">{formatProbability(contract.current_price)}</div>
              </div>
            ))}
          </div>
        </Panel>
      </section>
    </>
  );
}
