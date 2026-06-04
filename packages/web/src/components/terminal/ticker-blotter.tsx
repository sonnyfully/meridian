"use client";

import { formatDateTime, formatProbability } from "@/lib/format";
import type { PaperPortfolio } from "@/types/api";
import { Badge, Panel } from "@/components/ui/primitives";

export function TickerBlotter({
  ticker,
  portfolio,
}: {
  ticker: string;
  portfolio: PaperPortfolio | null | undefined;
}) {
  const positions =
    portfolio?.positions.filter((position) => position.option.underlying.ticker === ticker) ?? [];
  const fills =
    portfolio?.fills
      .filter((fill) => fill.option.underlying.ticker === ticker)
      .slice()
      .reverse()
      .slice(0, 4) ?? [];

  return (
    <Panel
      title="Ticker Blotter"
      eyebrow={ticker}
      aside={
        <div className="quote-ladder__aside">
          <Badge tone="accent">{positions.length} positions</Badge>
          <Badge tone="default">{fills.length} recent fills</Badge>
        </div>
      }
    >
      <div className="ticker-blotter">
        <div className="ticker-blotter__section">
          <div className="ticker-blotter__section-title">Open positions</div>
          {positions.length === 0 ? (
            <div className="empty-state">No open paper positions in this market yet.</div>
          ) : (
            positions.map((position) => (
              <div
                key={`${position.option.option_type}-${position.option.strike}-${position.option.expiry}`}
                className="ticker-blotter__row"
              >
                <div>
                  <strong>
                    {position.side.toUpperCase()} {position.option.option_type.toUpperCase()}{" "}
                    {formatProbability(position.option.strike)}
                  </strong>
                  <span>
                    Qty {position.quantity} • Entry {formatProbability(position.avg_entry_price, "cents")}
                  </span>
                </div>
                <div className="ticker-blotter__mark">
                  {position.mark_price == null ? "Unmarked" : formatProbability(position.mark_price, "cents")}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="ticker-blotter__section">
          <div className="ticker-blotter__section-title">Recent fills</div>
          {fills.length === 0 ? (
            <div className="empty-state">Nothing filled yet for this ticker.</div>
          ) : (
            fills.map((fill, index) => (
              <div
                key={`${fill.filled_at}-${fill.option.option_type}-${fill.option.strike}-${index}`}
                className="ticker-blotter__row"
              >
                <div>
                  <strong>
                    {fill.side.toUpperCase()} {fill.option.option_type.toUpperCase()} {formatProbability(fill.option.strike)}
                  </strong>
                  <span>{formatDateTime(fill.filled_at)}</span>
                </div>
                <div className="ticker-blotter__mark">{formatProbability(fill.fill_price, "cents")}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </Panel>
  );
}
