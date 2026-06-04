"use client";

import Link from "next/link";

import { formatCompactNumber, formatDateShort, formatMarketTicker, formatProbability } from "@/lib/format";
import type { Contract } from "@/types/api";
import { Badge, Panel } from "@/components/ui/primitives";

export function MarketCard({ contract }: { contract: Contract }) {
  const spread = contract.ask - contract.bid;

  return (
    <Panel
      className="market-card"
      eyebrow={formatMarketTicker(contract.series_ticker)}
      title={contract.title}
      aside={<Badge tone="live">{contract.category}</Badge>}
    >
      <div className="market-card__signal">
        <span className="market-card__status">{contract.status}</span>
        <span>{formatCompactNumber(contract.volume_24h)} volume / 24h</span>
      </div>
      <div className="market-card__metrics">
        <div>
          <div className="market-card__label">Probability</div>
          <div className="market-card__price">{formatProbability(contract.current_price)}</div>
        </div>
        <div>
          <div className="market-card__label">Bid / Ask</div>
          <div className="market-card__value">
            {formatProbability(contract.bid, "cents")} / {formatProbability(contract.ask, "cents")}
          </div>
        </div>
        <div>
          <div className="market-card__label">Spread</div>
          <div className="market-card__value">{formatProbability(spread, "cents")}</div>
        </div>
      </div>
      <div className="market-card__probability-band" aria-label="Probability band">
        <div className="market-card__probability-fill" style={{ width: `${contract.current_price * 100}%` }} />
        <span className="market-card__probability-marker market-card__probability-marker--bid" style={{ left: `${contract.bid * 100}%` }} />
        <span className="market-card__probability-marker market-card__probability-marker--ask" style={{ left: `${contract.ask * 100}%` }} />
      </div>
      <div className="market-card__probability-scale">
        <span>0%</span>
        <span>{formatProbability(contract.current_price)}</span>
        <span>100%</span>
      </div>
      <div className="market-card__footer">
        <div className="market-card__facts">
          <span>{formatCompactNumber(contract.open_interest)} OI</span>
          <span>Resolves {formatDateShort(contract.resolution_date)}</span>
        </div>
        <Link href={`/markets/${contract.ticker}`} className="market-card__cta">
          Open terminal
        </Link>
      </div>
    </Panel>
  );
}
