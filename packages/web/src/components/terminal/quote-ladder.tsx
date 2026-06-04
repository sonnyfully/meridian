"use client";

import { formatProbability } from "@/lib/format";
import type { PaperBookLevel, PaperBookSnapshot, PricingResult } from "@/types/api";
import { Badge, Panel } from "@/components/ui/primitives";

function breakeven(pricing: PricingResult): number {
  if (pricing.option.option_type === "call") {
    return Math.min(1, pricing.option.strike + pricing.ask);
  }
  return Math.max(0, pricing.option.strike - pricing.ask);
}

function renderDepth(levels: PaperBookLevel[], emptyLabel: string) {
  if (!levels.length) {
    return <div className="quote-ladder__depth-empty">{emptyLabel}</div>;
  }
  return levels.map((level) => (
    <div key={`${level.price}-${level.order_count}`} className="quote-ladder__depth-row">
      <strong>{formatProbability(level.price, "cents")}</strong>
      <span>{level.quantity} qty</span>
      <span>{level.order_count} orders</span>
    </div>
  ));
}

export function QuoteLadder({
  pricing,
  book
}: {
  pricing: PricingResult | null;
  book: PaperBookSnapshot | null;
}) {
  if (!pricing) {
    return (
      <Panel title="Quote Ladder" eyebrow="Executable">
        <div className="empty-state">
          Select an option to see participant depth, model backstop quotes, and break-even framing.
        </div>
      </Panel>
    );
  }

  const spread = pricing.ask - pricing.bid;
  const referenceGap = pricing.reference_price == null ? null : pricing.reference_price - pricing.price;

  return (
    <Panel
      title="Quote Ladder"
      eyebrow={pricing.option.option_type.toUpperCase()}
      aside={
        <div className="quote-ladder__aside">
          <Badge tone={pricing.validation_passed ? "positive" : "warning"}>
            {pricing.validation_passed ? "Validated" : "Flagged"}
          </Badge>
          <Badge tone="accent">{pricing.model_used.replaceAll("_", " ")}</Badge>
          {book ? <Badge tone="live">{book.mode}</Badge> : null}
        </div>
      }
    >
      <div className="quote-ladder">
        <div className="quote-ladder__depth">
          <div className="quote-ladder__depth-side">
            <span className="quote-ladder__depth-label">Participant bids</span>
            {renderDepth(book?.bids ?? [], "No resting bids")}
          </div>
          <div className="quote-ladder__depth-side">
            <span className="quote-ladder__depth-label">Participant asks</span>
            {renderDepth(book?.asks ?? [], "No resting asks")}
          </div>
        </div>

        <div className="quote-ladder__prices">
          <div className="quote-ladder__price quote-ladder__price--bid">
            <span>Bid</span>
            <strong>{formatProbability(book?.model_bid ?? pricing.bid, "cents")}</strong>
          </div>
          <div className="quote-ladder__price quote-ladder__price--mid">
            <span>Model</span>
            <strong>{formatProbability(book?.model_price ?? pricing.price, "cents")}</strong>
          </div>
          <div className="quote-ladder__price quote-ladder__price--ask">
            <span>Ask</span>
            <strong>{formatProbability(book?.model_ask ?? pricing.ask, "cents")}</strong>
          </div>
        </div>

        <div className="quote-ladder__details">
          <div>
            <span>Spread</span>
            <strong>{formatProbability(spread, "cents")}</strong>
          </div>
          <div>
            <span>Break-even</span>
            <strong>{formatProbability(breakeven(pricing))}</strong>
          </div>
          <div>
            <span>Lifecycle</span>
            <strong>{pricing.option.lifecycle_phase}</strong>
          </div>
          <div>
            <span>Reference gap</span>
            <strong>{referenceGap == null ? "None" : formatProbability(referenceGap, "cents")}</strong>
          </div>
          {book?.mode === "batch" ? (
            <>
              <div>
                <span>Indicative price</span>
                <strong>
                  {book.indicative_clearing_price == null
                    ? "Waiting"
                    : formatProbability(book.indicative_clearing_price, "cents")}
                </strong>
              </div>
              <div>
                <span>Indicative match</span>
                <strong>{book.indicative_matched_quantity ?? 0} qty</strong>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </Panel>
  );
}
