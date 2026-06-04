"use client";

import { useUnderlyingOrderbook } from "@/hooks/useLiveMarkets";
import { formatCompactNumber, formatDateTime, formatProbability } from "@/lib/format";
import { Badge, Panel } from "@/components/ui/primitives";

export function UnderlyingOrderbookPanel({ ticker }: { ticker: string }) {
  const orderbookQuery = useUnderlyingOrderbook(ticker);
  const orderbook = orderbookQuery.data;

  return (
    <Panel
      title="Underlying Orderbook"
      eyebrow="Kalshi Market Depth"
      aside={orderbook ? <Badge tone="live">{orderbook.source}</Badge> : null}
    >
      {orderbookQuery.isLoading && !orderbook ? <div className="page-message">Loading live underlying orderbook...</div> : null}
      {orderbookQuery.isError ? <div className="ticket__error">Unable to load Kalshi orderbook depth.</div> : null}
      {orderbook ? (
        <>
          <div className="ticket__preview">
            <div>
              <span>Best YES</span>
              <strong>{orderbook.best_yes_bid == null ? "n/a" : formatProbability(orderbook.best_yes_bid, "cents")}</strong>
            </div>
            <div>
              <span>YES ask</span>
              <strong>{orderbook.best_yes_ask == null ? "n/a" : formatProbability(orderbook.best_yes_ask, "cents")}</strong>
            </div>
            <div>
              <span>Updated</span>
              <strong>{formatDateTime(orderbook.updated_at)}</strong>
            </div>
          </div>
          <div className="ui-table">
            <div className="ui-table__row ui-table__row--header">
              <span>YES bids</span>
              <span>Qty</span>
              <span>NO bids</span>
              <span>Qty</span>
            </div>
            {Array.from({ length: Math.max(orderbook.yes_bids.length, orderbook.no_bids.length, 3) }).map((_, index) => {
              const yes = orderbook.yes_bids[index];
              const no = orderbook.no_bids[index];
              return (
                <div key={index} className="ui-table__row">
                  <span>{yes ? formatProbability(yes.price, "cents") : " "}</span>
                  <span>{yes ? formatCompactNumber(yes.quantity) : " "}</span>
                  <span>{no ? formatProbability(no.price, "cents") : " "}</span>
                  <span>{no ? formatCompactNumber(no.quantity) : " "}</span>
                </div>
              );
            })}
          </div>
        </>
      ) : null}
    </Panel>
  );
}
