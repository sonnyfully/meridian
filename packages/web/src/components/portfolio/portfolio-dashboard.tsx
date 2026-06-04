"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { PaperOrdersHistory, WorkingOrdersPanel } from "@/components/paper/working-orders-panel";
import { usePaperOrder } from "@/hooks/usePaperOrder";
import { usePaperRoll } from "@/hooks/usePaperRoll";
import { usePaperPortfolio } from "@/hooks/usePaperPortfolio";
import { usePaperOrders } from "@/hooks/usePaperOrders";
import { useOptionChain } from "@/hooks/useOptionChain";
import { formatCompactNumber, formatDateTime, formatProbability, formatSigned } from "@/lib/format";
import { buildSelectionQuery, findPricing, selectionFromPosition } from "@/lib/option-helpers";
import type { ApiError } from "@/lib/api";
import type { PaperPosition } from "@/types/api";
import { Badge, Button, Dialog, Metric, Panel, Select, Tabs } from "@/components/ui/primitives";

interface FlattenSummary {
  closed: string[];
  failed: { label: string; message: string } | null;
}

interface RollSummary {
  status: "completed" | "partial";
  message: string;
  href: string;
  cta: string;
}

function positionLabel(position: PaperPosition): string {
  return `${position.option.option_type.toUpperCase()} ${formatProbability(position.option.strike, "cents")}`;
}

function closeSide(position: PaperPosition): "buy" | "sell" {
  return position.side === "long" ? "sell" : "buy";
}

function unrealizedPnl(position: PaperPosition): number {
  if (position.mark_price == null) {
    return 0;
  }
  const signedQuantity = position.side === "long" ? position.quantity : -position.quantity;
  return (position.mark_price - position.avg_entry_price) * signedQuantity;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string") {
    return error.message;
  }
  return "Unable to close the position.";
}

export function PortfolioDashboard() {
  const portfolioQuery = usePaperPortfolio();
  const ordersQuery = usePaperOrders();
  const [tab, setTab] = useState<"positions" | "fills" | "working">("positions");
  const orderMutation = usePaperOrder();
  const rollMutation = usePaperRoll();
  const [closingPosition, setClosingPosition] = useState<PaperPosition | null>(null);
  const [rollingPosition, setRollingPosition] = useState<PaperPosition | null>(null);
  const [rollTemplate, setRollTemplate] = useState<"same_strike" | "vertical" | "diagonal">("same_strike");
  const [rollTargetExpiry, setRollTargetExpiry] = useState("");
  const [rollTargetStrike, setRollTargetStrike] = useState<number | null>(null);
  const [flattenSummary, setFlattenSummary] = useState<FlattenSummary | null>(null);
  const [rollSummary, setRollSummary] = useState<RollSummary | null>(null);
  const [rollMessage, setRollMessage] = useState<string | null>(null);
  const rollChainQuery = useOptionChain(rollingPosition?.option.underlying.ticker ?? "", "trading");

  const rollExpiryOptions = useMemo(
    () =>
      (rollChainQuery.data?.expiries ?? []).filter((expiry) => expiry !== rollingPosition?.option.expiry),
    [rollChainQuery.data?.expiries, rollingPosition?.option.expiry]
  );
  const rollStrikeOptions = useMemo(
    () =>
      (rollChainQuery.data?.strikes ?? []).filter((strike) =>
        rollTemplate === "same_strike" ? strike === rollingPosition?.option.strike : strike !== rollingPosition?.option.strike
      ),
    [rollChainQuery.data?.strikes, rollTemplate, rollingPosition?.option.strike]
  );

  useEffect(() => {
    if (!rollExpiryOptions.length) {
      setRollTargetExpiry("");
      return;
    }
    if (!rollTargetExpiry || !rollExpiryOptions.includes(rollTargetExpiry)) {
      setRollTargetExpiry(rollExpiryOptions[0]);
    }
  }, [rollExpiryOptions, rollTargetExpiry]);

  useEffect(() => {
    if (!rollingPosition) {
      setRollTemplate("same_strike");
      setRollTargetStrike(null);
      return;
    }
    if (rollTemplate === "same_strike") {
      setRollTargetStrike(rollingPosition.option.strike);
      return;
    }
    const defaultStrike = rollStrikeOptions[0] ?? rollingPosition.option.strike;
    if (rollTargetStrike === null || !rollStrikeOptions.includes(rollTargetStrike)) {
      setRollTargetStrike(defaultStrike);
    }
  }, [rollStrikeOptions, rollTargetStrike, rollTemplate, rollingPosition]);

  if (portfolioQuery.isLoading) {
    return <div className="page-message">Loading paper portfolio...</div>;
  }

  if (portfolioQuery.isError || !portfolioQuery.data) {
    return <div className="page-message">Unable to load the paper portfolio.</div>;
  }

  const { portfolio, daily_pnl, day_start_equity, reserved_order_cash, reserved_order_margin, available_to_trade } =
    portfolioQuery.data;
  const canPreviewRoll = Boolean(
    rollChainQuery.data &&
      Array.isArray(rollChainQuery.data.strikes) &&
      Array.isArray(rollChainQuery.data.calls) &&
      Array.isArray(rollChainQuery.data.puts)
  );
  const currentRollPricing = rollingPosition && rollChainQuery.data && canPreviewRoll
    ? findPricing(rollChainQuery.data, selectionFromPosition(rollingPosition))
    : null;
  const targetRollPricing = rollingPosition && rollChainQuery.data && canPreviewRoll && rollTargetStrike !== null
    ? findPricing(rollChainQuery.data, {
        expiry: rollTargetExpiry,
        strike: rollTargetStrike,
        optionType: rollingPosition.option.option_type,
      })
    : null;
  const estimatedRollCashflow = rollingPosition && currentRollPricing && targetRollPricing
    ? rollingPosition.side === "long"
      ? currentRollPricing.bid * rollingPosition.quantity - targetRollPricing.ask * rollingPosition.quantity
      : targetRollPricing.bid * rollingPosition.quantity - currentRollPricing.ask * rollingPosition.quantity
    : null;
  const estimatedDeltaChange = rollingPosition && currentRollPricing && targetRollPricing
    ? (targetRollPricing.greeks.delta - currentRollPricing.greeks.delta) *
      (rollingPosition.side === "long" ? rollingPosition.quantity : -rollingPosition.quantity)
    : null;
  const estimatedVegaChange = rollingPosition && currentRollPricing && targetRollPricing
    ? (targetRollPricing.greeks.vega - currentRollPricing.greeks.vega) *
      (rollingPosition.side === "long" ? rollingPosition.quantity : -rollingPosition.quantity)
    : null;

  function buildRollHref(position: PaperPosition, targetExpiry: string, targetStrike: number = position.option.strike): string {
    const params = buildSelectionQuery({
      expiry: targetExpiry,
      strike: targetStrike,
      optionType: position.option.option_type,
    });
    return `/markets/${position.option.underlying.ticker}?${params.toString()}`;
  }

  async function submitClose(position: PaperPosition) {
    await orderMutation.mutateAsync({
      underlying_ticker: position.option.underlying.ticker,
      option_type: position.option.option_type,
      strike: position.option.strike,
      expiry: position.option.expiry,
      side: closeSide(position),
      quantity: position.quantity,
      profile: "trading",
      order_type: "market",
      limit_price: null,
      time_in_force: "gtc",
      expires_at: null
    });
  }

  async function flattenAll() {
    const positions = [...portfolio.positions];
    if (!positions.length) {
      return;
    }
    setFlattenSummary(null);
    const closed: string[] = [];

    for (const position of positions) {
      try {
        await submitClose(position);
        closed.push(`${closeSide(position).toUpperCase()} ${positionLabel(position)} x${position.quantity}`);
      } catch (error) {
        setFlattenSummary({
          closed,
          failed: {
            label: `${closeSide(position).toUpperCase()} ${positionLabel(position)} x${position.quantity}`,
            message: errorMessage(error)
          }
        });
        return;
      }
    }

    setFlattenSummary({
      closed,
      failed: null
    });
  }

  async function submitRoll(position: PaperPosition) {
    if (!rollTargetExpiry) {
      setRollMessage("Choose a target expiry before submitting the roll.");
      return;
    }
    const targetStrike = rollTemplate === "same_strike" ? position.option.strike : rollTargetStrike;
    if (targetStrike === null) {
      setRollMessage("Choose a target strike before submitting the roll.");
      return;
    }
    const result = await rollMutation.mutateAsync(
      rollTemplate === "same_strike"
        ? {
            underlying_ticker: position.option.underlying.ticker,
            option_type: position.option.option_type,
            strike: position.option.strike,
            expiry: position.option.expiry,
            target_expiry: rollTargetExpiry,
            quantity: position.quantity,
            profile: "trading",
            order_type: "market",
          }
        : {
            mode: "strategy",
            underlying_ticker: position.option.underlying.ticker,
            profile: "trading",
            order_type: "market",
            close_legs: [
              {
                option_type: position.option.option_type,
                strike: position.option.strike,
                expiry: position.option.expiry,
                quantity: position.quantity,
              },
            ],
            open_legs: [
              {
                option_type: position.option.option_type,
                strike: targetStrike,
                expiry: rollTargetExpiry,
                quantity: position.quantity,
              },
            ],
          }
    );
    if (result.status === "rejected") {
      setRollMessage(result.message ?? "Unable to roll the position.");
      return;
    }

    setRollSummary({
      status: result.status,
      message:
        result.status === "completed"
          ? `Rolled ${positionLabel(position)} x${position.quantity} into ${formatDateTime(rollTargetExpiry)}.`
          : result.message ?? "Close filled, but the reopen leg needs manual follow-up.",
      href: buildRollHref(position, rollTargetExpiry, targetStrike),
      cta: result.status === "completed" ? "View new expiry" : "Retry open in terminal",
    });
    setRollMessage(null);
    setRollingPosition(null);
  }

  return (
    <div className="portfolio-page">
      <section className="page-header">
        <div>
          <div className="page-header__eyebrow">Paper Portfolio</div>
          <h1 className="page-header__title">Portfolio.</h1>
          <p className="page-header__body">Live P&amp;L, margin, and open exposure for the simulated account.</p>
        </div>
        <div className="page-header__meta">
          <Badge tone="accent">{portfolio.positions.length} open positions</Badge>
          <Badge tone="default">Updated {formatDateTime(portfolio.last_updated)}</Badge>
          <Button variant="secondary" onClick={() => void flattenAll()} disabled={!portfolio.positions.length || orderMutation.isPending}>
            {orderMutation.isPending ? "Closing..." : "Flatten All"}
          </Button>
        </div>
      </section>

      {flattenSummary ? (
        <div className={flattenSummary.failed ? "ticket__error" : "ticket__success"}>
          {flattenSummary.failed ? (
            <>
              Closed {flattenSummary.closed.length} position{flattenSummary.closed.length === 1 ? "" : "s"} before stopping.
              {" "}
              Failed on {flattenSummary.failed.label}: {flattenSummary.failed.message}
            </>
          ) : (
            <>Flattened {flattenSummary.closed.length} position{flattenSummary.closed.length === 1 ? "" : "s"}.</>
          )}
        </div>
      ) : null}

      {rollSummary ? (
        <div className={rollSummary.status === "partial" ? "ticket__error" : "ticket__success"}>
          {rollSummary.message}{" "}
          <Link href={rollSummary.href} className="ui-button ui-button--ghost">
            {rollSummary.cta}
          </Link>
        </div>
      ) : null}

      {portfolio.warnings.length > 0 ? (
        <Panel title="Warnings" eyebrow="Circuit Breakers">
          <div className="warning-stack">
            {portfolio.warnings.map((warning) => (
              <Badge key={warning} tone="warning">
                {warning}
              </Badge>
            ))}
          </div>
        </Panel>
      ) : null}

      <section className="summary-grid">
        <Metric label="Cash" value={formatCompactNumber(portfolio.cash)} />
        <Metric label="Reserved Margin" value={formatCompactNumber(portfolio.reserved_margin)} />
        <Metric label="Order Cash Hold" value={formatCompactNumber(reserved_order_cash)} />
        <Metric label="Order Margin Hold" value={formatCompactNumber(reserved_order_margin)} />
        <Metric
          label="Realized P&L"
          value={formatSigned(portfolio.realized_pnl)}
          tone={portfolio.realized_pnl >= 0 ? "positive" : "negative"}
        />
        <Metric
          label="Unrealized P&L"
          value={formatSigned(portfolio.unrealized_pnl)}
          tone={portfolio.unrealized_pnl >= 0 ? "positive" : "negative"}
        />
        <Metric label="Daily P&L" value={formatSigned(daily_pnl)} tone={daily_pnl >= 0 ? "positive" : "negative"} />
        <Metric label="Day Start Equity" value={formatCompactNumber(day_start_equity)} />
        <Metric label="Available To Trade" value={formatCompactNumber(available_to_trade)} />
      </section>

      <section className="summary-grid">
        <Metric label="Delta" value={formatSigned(portfolio.aggregate_delta, 2)} />
        <Metric label="Gamma" value={formatSigned(portfolio.aggregate_gamma, 2)} />
        <Metric label="Vega" value={formatSigned(portfolio.aggregate_vega, 2)} />
        <Metric
          label="Theta"
          value={formatSigned(portfolio.aggregate_theta, 2)}
          tone={portfolio.aggregate_theta > 0 ? "accent" : "default"}
        />
      </section>

      <div className="portfolio-layout">
        <Panel title="Portfolio Ledger" eyebrow="Positions, fills, and orders">
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { label: "Positions", value: "positions" },
              { label: "Fills", value: "fills" },
              { label: "Working Orders", value: "working" }
            ]}
          />
          {tab === "positions" ? (
            <div className="list-table">
              {portfolio.positions.length === 0 ? <div className="empty-state">No paper positions yet.</div> : null}
              {portfolio.positions.map((position) => {
                const params = buildSelectionQuery(selectionFromPosition(position));
                const attribution = position.attribution ?? {
                  delta_pnl: 0,
                  theta_pnl: 0,
                  vega_pnl: 0,
                  residual_pnl: 0,
                };
                const pnl = unrealizedPnl(position);
                return (
                  <div
                    key={`${position.option.underlying.ticker}-${position.option.option_type}-${position.option.strike}-${position.option.expiry}`}
                    className={`list-table__row list-table__row--static ${pnl >= 0 ? "list-table__row--positive" : "list-table__row--negative"}`}
                  >
                    <div>
                      <div className="list-table__title portfolio-position-contract">
                        {position.option.option_type.toUpperCase()} {formatProbability(position.option.strike)}
                      </div>
                      <div className="list-table__meta">
                        {position.option.underlying.title} · {position.side} x{position.quantity}
                      </div>
                    </div>
                    <div className="list-table__meta list-table__meta--right">
                      <div className="portfolio-mark">{formatProbability(position.mark_price ?? position.avg_entry_price, "cents")}</div>
                      <div>Mark</div>
                    </div>
                    <div className={`list-table__value list-table__value--mono portfolio-pnl ${pnl >= 0 ? "list-table__value--positive" : "list-table__value--negative"}`}>
                      {formatSigned(pnl)}
                    </div>
                    <div className="list-table__meta" style={{ gridColumn: "1 / -1" }}>
                      Entry {formatProbability(position.avg_entry_price, "cents")}
                      {" · "}
                      Δ {formatSigned(attribution.delta_pnl)}
                      {" · "}
                      Θ {formatSigned(attribution.theta_pnl)}
                      {" · "}
                      V {formatSigned(attribution.vega_pnl)}
                      {" · "}
                      R {formatSigned(attribution.residual_pnl)}
                    </div>
                    <div className="portfolio-position-actions" style={{ gridColumn: "1 / -1" }}>
                      <Link
                        href={`/markets/${position.option.underlying.ticker}?${params.toString()}`}
                        className="ui-button ui-button--ghost"
                      >
                        View
                      </Link>
                      <Button variant="ghost" onClick={() => {
                        setRollingPosition(position);
                        setRollMessage(null);
                      }}>
                        Roll
                      </Button>
                      <Button variant="secondary" onClick={() => setClosingPosition(position)}>
                        Close
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
          {tab === "fills" ? (
            <div className="list-table">
              {portfolio.fills.length === 0 ? <div className="empty-state">No fills yet.</div> : null}
              {portfolio.fills.slice().reverse().map((fill, index) => (
                <div
                  key={`${fill.option.underlying.ticker}-${fill.filled_at}-${index}`}
                  className="list-table__row list-table__row--static"
                >
                  <div>
                    <div className="list-table__title">
                      {fill.side.toUpperCase()} {fill.option.option_type.toUpperCase()} {formatProbability(fill.option.strike)}
                    </div>
                    <div className="list-table__meta">{formatDateTime(fill.filled_at)}</div>
                  </div>
                  <div className="list-table__meta">Qty {fill.quantity}</div>
                  <div className="list-table__value">{formatProbability(fill.fill_price, "cents")}</div>
                </div>
              ))}
            </div>
          ) : null}
          {tab === "working" ? <WorkingOrdersPanel orders={ordersQuery.data} /> : null}
        </Panel>

        <PaperOrdersHistory orders={ordersQuery.data} />
      </div>

      <Dialog open={closingPosition !== null} title="Close Position">
        {closingPosition ? (
          <div className="close-position-dialog">
            <div className="ticket__preview">
              <div>
                <span>Action</span>
                <strong>{closeSide(closingPosition).toUpperCase()}</strong>
              </div>
              <div>
                <span>Contract</span>
                <strong>{positionLabel(closingPosition)}</strong>
              </div>
              <div>
                <span>Quantity</span>
                <strong>{closingPosition.quantity}</strong>
              </div>
            </div>
            <div className="ticket__context">
              This submits a market close through the existing paper order flow for {closingPosition.option.underlying.ticker}.
            </div>
            {orderMutation.isError ? <div className="ticket__error">{errorMessage(orderMutation.error as ApiError)}</div> : null}
            <div className="working-order-actions">
              <Button
                onClick={() =>
                  void submitClose(closingPosition).then(() => {
                    setClosingPosition(null);
                    setFlattenSummary(null);
                  })
                }
                disabled={orderMutation.isPending}
              >
                {orderMutation.isPending ? "Closing..." : "Submit Close"}
              </Button>
              <Button variant="ghost" onClick={() => setClosingPosition(null)} disabled={orderMutation.isPending}>
                Cancel
              </Button>
            </div>
          </div>
        ) : null}
      </Dialog>

      <Dialog open={rollingPosition !== null} title="Roll Position">
        {rollingPosition ? (
          <div className="close-position-dialog">
            <div className="ticket__preview">
              <div>
                <span>Current leg</span>
                <strong>{positionLabel(rollingPosition)}</strong>
              </div>
              <div>
                <span>Quantity</span>
                <strong>{rollingPosition.quantity}</strong>
              </div>
              <div>
                <span>Action</span>
                <strong>Close then reopen</strong>
              </div>
            </div>
            <div className="ticket__context">
              This sequential roll closes the current expiry first, then reopens the selected template in the target expiry.
            </div>
            <label className="settings-form__field">
              <span>Template</span>
              <Select
                value={rollTemplate}
                onChange={(event) => setRollTemplate(event.target.value as "same_strike" | "vertical" | "diagonal")}
                disabled={rollMutation.isPending}
              >
                <option value="same_strike">Same strike new expiry</option>
                <option value="vertical">Vertical</option>
                <option value="diagonal">Diagonal</option>
              </Select>
            </label>
            <label className="settings-form__field">
              <span>Target expiry</span>
              <Select
                value={rollTargetExpiry}
                onChange={(event) => setRollTargetExpiry(event.target.value)}
                disabled={rollChainQuery.isLoading || rollMutation.isPending}
              >
                {rollExpiryOptions.map((expiry) => (
                  <option key={expiry} value={expiry}>
                    {formatDateTime(expiry)}
                  </option>
                ))}
              </Select>
              <span className="settings-form__hint">
                Market-only roll. Strategy presets keep the same ticker and option type while adjusting expiry and, when selected, strike.
              </span>
            </label>
            {rollTemplate !== "same_strike" ? (
              <label className="settings-form__field">
                <span>Target strike</span>
                <Select
                  value={rollTargetStrike === null ? "" : String(rollTargetStrike)}
                  onChange={(event) => setRollTargetStrike(Number(event.target.value))}
                  disabled={rollChainQuery.isLoading || rollMutation.isPending}
                >
                  {rollStrikeOptions.map((strike) => (
                    <option key={strike} value={strike}>
                      {formatProbability(strike, "cents")}
                    </option>
                  ))}
                </Select>
              </label>
            ) : null}
            {estimatedRollCashflow !== null ? (
              <div className="ticket__preview">
                <div>
                  <span>Estimated {estimatedRollCashflow >= 0 ? "credit" : "debit"}</span>
                  <strong>{formatSigned(estimatedRollCashflow)}</strong>
                </div>
                <div>
                  <span>Delta change</span>
                  <strong>{estimatedDeltaChange === null ? "n/a" : formatSigned(estimatedDeltaChange, 2)}</strong>
                </div>
                <div>
                  <span>Vega change</span>
                  <strong>{estimatedVegaChange === null ? "n/a" : formatSigned(estimatedVegaChange, 2)}</strong>
                </div>
              </div>
            ) : null}
            {rollChainQuery.isLoading ? <div className="page-message">Loading available expiries...</div> : null}
            {!rollChainQuery.isLoading && !rollExpiryOptions.length ? (
              <div className="ticket__error">No alternate expiries are available for this contract.</div>
            ) : null}
            {!rollChainQuery.isLoading && rollTemplate !== "same_strike" && !rollStrikeOptions.length ? (
              <div className="ticket__error">No alternate strikes are available for this template.</div>
            ) : null}
            {rollMessage ? <div className="ticket__error">{rollMessage}</div> : null}
            {rollMutation.isError ? <div className="ticket__error">{errorMessage(rollMutation.error as ApiError)}</div> : null}
            <div className="working-order-actions">
              <Button
                onClick={() => void submitRoll(rollingPosition)}
                disabled={
                  rollMutation.isPending ||
                  !rollTargetExpiry ||
                  !rollExpiryOptions.length ||
                  (rollTemplate !== "same_strike" && !rollStrikeOptions.length)
                }
              >
                {rollMutation.isPending ? "Rolling..." : "Submit Roll"}
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setRollingPosition(null);
                  setRollMessage(null);
                }}
                disabled={rollMutation.isPending}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
