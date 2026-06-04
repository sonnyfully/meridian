"use client";

import { useEffect, useMemo, useState } from "react";

import { usePaperOrder } from "@/hooks/usePaperOrder";
import { formatProbability } from "@/lib/format";
import type { PaperBookSnapshot, PaperOrderType, PaperTimeInForce, PricingResult, ProfileMode } from "@/types/api";
import { Badge, Button, Input, Panel, Select, Tabs } from "@/components/ui/primitives";

export function OrderTicket({
  pricing,
  book,
  profile,
  ticker
}: {
  pricing: PricingResult | null;
  book: PaperBookSnapshot | null;
  profile: ProfileMode;
  ticker: string;
}) {
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [quantity, setQuantity] = useState(10000);
  const [orderType, setOrderType] = useState<PaperOrderType>("market");
  const [timeInForce, setTimeInForce] = useState<PaperTimeInForce>("gtc");
  const [limitPrice, setLimitPrice] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const orderMutation = usePaperOrder();

  useEffect(() => {
    if (!pricing) {
      return;
    }
    const quote = side === "buy" ? pricing.ask : pricing.bid;
    setLimitPrice(quote.toFixed(3));
  }, [pricing, side]);

  useEffect(() => {
    if (book?.mode === "batch" && orderType === "market") {
      setOrderType("limit");
    }
  }, [book?.mode, orderType]);

  const effectivePrice = useMemo(() => {
    if (!pricing) {
      return 0;
    }
    if (orderType === "market") {
      return side === "buy" ? pricing.ask : pricing.bid;
    }
    return Number(limitPrice) || 0;
  }, [limitPrice, orderType, pricing, side]);

  const participantCross = useMemo(() => {
    if (!book) {
      return 0;
    }
    const opposingLevels = side === "buy" ? book.asks : book.bids;
    if (orderType === "market") {
      return opposingLevels.reduce((total, level) => total + level.quantity, 0);
    }
    const parsedLimit = Number(limitPrice);
    if (!Number.isFinite(parsedLimit)) {
      return 0;
    }
    return opposingLevels
      .filter((level) => (side === "buy" ? level.price <= parsedLimit : level.price >= parsedLimit))
      .reduce((total, level) => total + level.quantity, 0);
  }, [book, limitPrice, orderType, side]);

  const executionHint = useMemo(() => {
    if (!book) {
      return "Paper market maker liquidity is available for immediate model-backed fills.";
    }
    if (book.mode === "batch") {
      return book.next_auction_at
        ? `Queued for batch auction at ${new Date(book.next_auction_at).toLocaleTimeString([], {
            hour: "numeric",
            minute: "2-digit"
          })}.`
        : "Queued for the next batch auction.";
    }
    if (participantCross > 0) {
      return `Likely to cross ${Math.min(participantCross, quantity)} contracts in participant liquidity first.`;
    }
    if (orderType === "market") {
      return "No participant depth visible, so residual size falls through to the model backstop.";
    }
    return "If unmatched by participants, this order will rest in the shared paper book.";
  }, [book, orderType, participantCross, quantity]);

  async function submit() {
    if (!pricing) {
      return;
    }
    try {
      await orderMutation.mutateAsync({
        underlying_ticker: ticker,
        option_type: pricing.option.option_type,
        strike: pricing.option.strike,
        expiry: pricing.option.expiry,
        side,
        quantity,
        profile,
        order_type: orderType,
        limit_price: orderType === "limit" ? Number(limitPrice) : null,
        time_in_force: timeInForce,
        expires_at: timeInForce === "gtd" && expiresAt ? new Date(expiresAt).toISOString() : null
      });
    } catch {
      // React Query stores and renders the error below; keep the demo page alive.
    }
  }

  return (
    <Panel title="Order Ticket" eyebrow="Paper Trade">
      {pricing ? (
        <>
          <div className="ticket__summary">
            <div>
              <div className="ticket__label">Selected</div>
              <div className="ticket__value">
                {pricing.option.option_type.toUpperCase()} {formatProbability(pricing.option.strike)}
              </div>
            </div>
            <Badge tone={side === "buy" ? "positive" : "negative"}>{side.toUpperCase()}</Badge>
          </div>
          <Tabs
            value={side}
            onChange={setSide}
            items={[
              { label: "Buy", value: "buy" },
              { label: "Sell", value: "sell" }
            ]}
          />
          <div className="ticket__field">
            <label className="ticket__label" htmlFor="order-type">
              Order Type
            </label>
            <Select
              id="order-type"
              value={orderType}
              onChange={(event) => setOrderType(event.target.value as PaperOrderType)}
            >
              <option value="limit">Limit</option>
              <option value="market" disabled={book?.mode === "batch"}>
                Market
              </option>
            </Select>
          </div>
          {orderType === "limit" ? (
            <div className="ticket__field">
              <label className="ticket__label" htmlFor="limit-price">
                Limit Price
              </label>
              <Input
                id="limit-price"
                min={0}
                max={1}
                step={0.001}
                type="number"
                value={limitPrice}
                onChange={(event) => setLimitPrice(event.target.value)}
              />
            </div>
          ) : null}
          <div className="ticket__field">
            <label className="ticket__label" htmlFor="quantity">
              Quantity
            </label>
            <Input
              id="quantity"
              min={1}
              step={1}
              type="number"
              value={quantity}
              onChange={(event) => setQuantity(Math.max(1, Number(event.target.value) || 1))}
            />
          </div>
          <div className="ticket__field">
            <label className="ticket__label" htmlFor="time-in-force">
              Time In Force
            </label>
            <Select
              id="time-in-force"
              value={timeInForce}
              onChange={(event) => setTimeInForce(event.target.value as PaperTimeInForce)}
            >
              <option value="gtc">GTC</option>
              <option value="gtd">GTD</option>
            </Select>
          </div>
          {timeInForce === "gtd" ? (
            <div className="ticket__field">
              <label className="ticket__label" htmlFor="expiry-at">
                Expire At
              </label>
              <Input
                id="expiry-at"
                type="datetime-local"
                value={expiresAt}
                onChange={(event) => setExpiresAt(event.target.value)}
              />
            </div>
          ) : null}
          <div className="ticket__preview ticket__preview--order">
            <div className="ticket__preview-primary">
              <span>{orderType === "market" ? "Estimated premium" : "Reserved notional"}</span>
              <strong>{formatProbability(effectivePrice * quantity, "cents")}</strong>
            </div>
            <div className="ticket__preview">
              <div>
                <span>{orderType === "market" ? "Expected fill" : "Limit price"}</span>
                <strong>{formatProbability(effectivePrice, "cents")}</strong>
              </div>
              <div>
                <span>{book?.mode === "batch" ? "Indicative match" : "Participant depth"}</span>
                <strong>{book?.mode === "batch" ? `${book.indicative_matched_quantity ?? 0} qty` : `${participantCross} qty`}</strong>
              </div>
            </div>
          </div>
          <div className="ticket__context">{executionHint}</div>
          {book?.mode === "batch" ? (
            <div className="ticket__context ticket__context--muted">Batch books only accept priced limit orders.</div>
          ) : null}
          {orderMutation.isError ? (
            <div className="ticket__error">
              {"message" in orderMutation.error ? String(orderMutation.error.message) : "Order failed"}
            </div>
          ) : null}
          {orderMutation.data ? (
            <div className="ticket__success">
              {orderMutation.data.order.status === "working"
                ? "Order is working in the paper book."
                : orderMutation.data.order.status === "filled"
                  ? "Order filled and portfolio refreshed."
                  : `Order ${orderMutation.data.order.status}.`}
            </div>
          ) : null}
          <Button className="ui-button--full ui-button--tall" onClick={submit} disabled={!pricing || orderMutation.isPending}>
            {orderMutation.isPending
              ? "Submitting..."
              : book?.mode === "batch"
                ? "Join Auction Book"
                : orderType === "market"
                  ? "Sweep Market"
                  : participantCross > 0
                    ? "Cross Participant Book"
                    : "Rest Limit Order"}
          </Button>
        </>
      ) : (
        <div className="empty-state">Select an option from the chain to stage a paper order.</div>
      )}
    </Panel>
  );
}
