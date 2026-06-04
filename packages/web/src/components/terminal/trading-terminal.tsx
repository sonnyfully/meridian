"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { ApiError } from "@/lib/api";
import { useContractHistory } from "@/hooks/useContractHistory";
import { useContract, useContracts } from "@/hooks/useContracts";
import { usePaperBook } from "@/hooks/usePaperBook";
import { usePaperOrders } from "@/hooks/usePaperOrders";
import { useEvents, usePaperPortfolio } from "@/hooks/usePaperPortfolio";
import { useOptionChain } from "@/hooks/useOptionChain";
import { usePriceStream } from "@/hooks/usePriceStream";
import {
  useCreateReplaySession,
  useDeleteReplaySession,
  useReplaySession,
  useSeekReplaySession,
  useSubmitReplayOrder,
} from "@/hooks/useReplaySession";
import { buildSelectionQuery, defaultSelection, findPricing, parseSelection } from "@/lib/option-helpers";
import { formatCompactNumber, formatDateTime, formatMarketTicker, formatProbability } from "@/lib/format";
import { useSettings } from "@/providers/settings-provider";
import type { CallPutEmphasis, PriceDisplayMode, ProfileMode } from "@/types/api";
import { MarketTape } from "@/components/markets/market-tape";
import { WorkingOrdersPanel } from "@/components/paper/working-orders-panel";
import { ExpiryStrip } from "@/components/terminal/expiry-strip";
import { GreeksPanel } from "@/components/terminal/greeks-panel";
import { MarketHistoryPanel } from "@/components/terminal/market-history-panel";
import { EventTimeline } from "@/components/terminal/event-timeline";
import { OptionChainTable } from "@/components/terminal/option-chain-table";
import { OrderTicket } from "@/components/terminal/order-ticket";
import { PayoffDiagram } from "@/components/terminal/payoff-diagram";
import { QuoteLadder } from "@/components/terminal/quote-ladder";
import { TickerBlotter } from "@/components/terminal/ticker-blotter";
import { UnderlyingOrderbookPanel } from "@/components/terminal/underlying-orderbook-panel";
import { VolSurfacePanel } from "@/components/terminal/vol-surface-panel";
import { Badge, Button, Input, LivePill, Panel, Select, Tabs } from "@/components/ui/primitives";

function getQueryErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Unknown API error";
}

export function TradingTerminal({ ticker }: { ticker: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { settings, updateSettings } = useSettings();
  const profile = (searchParams.get("profile") as ProfileMode | null) ?? settings.lastProfile;
  const displayMode = (searchParams.get("display") as PriceDisplayMode | null) ?? "probability";
  const emphasis = (searchParams.get("emphasis") as CallPutEmphasis | null) ?? "balanced";

  const contractQuery = useContract(ticker);
  const contractsQuery = useContracts();
  const shouldUseLiveStream = contractQuery.data?.terminal_supported === true;
  const shouldFetchChainRest = Boolean(contractQuery.data) && contractQuery.data?.terminal_supported !== false && !shouldUseLiveStream;
  const chainQuery = useOptionChain(ticker, profile, shouldFetchChainRest);
  const [historyRange, setHistoryRange] = useState<"1h" | "4h" | "1d" | "1w">("1d");
  const [replaySessionId, setReplaySessionId] = useState<string | null>(null);
  const [replaySide, setReplaySide] = useState<"buy" | "sell">("buy");
  const [replayOrderType, setReplayOrderType] = useState<"market" | "limit">("market");
  const [replayQuantity, setReplayQuantity] = useState("1");
  const [replayLimitPrice, setReplayLimitPrice] = useState("");
  const stream = usePriceStream(ticker, profile, shouldUseLiveStream);
  const eventsQuery = useEvents(ticker, false);
  const portfolioQuery = usePaperPortfolio();
  const ordersQuery = usePaperOrders();
  const replaySessionQuery = useReplaySession(replaySessionId);
  const createReplaySessionMutation = useCreateReplaySession();
  const seekReplaySessionMutation = useSeekReplaySession();
  const submitReplayOrderMutation = useSubmitReplayOrder();
  const deleteReplaySessionMutation = useDeleteReplaySession();
  const parsedReplayQuantity = Number(replayQuantity);
  const parsedReplayLimitPrice = Number(replayLimitPrice);
  const hasValidReplayQuantity = Number.isFinite(parsedReplayQuantity) && parsedReplayQuantity >= 1;
  const hasValidReplayLimitPrice =
    replayOrderType !== "limit" ||
    (Number.isFinite(parsedReplayLimitPrice) && parsedReplayLimitPrice >= 0 && parsedReplayLimitPrice <= 1);

  const chain = stream.chain ?? chainQuery.data ?? null;
  const selectionFromQuery = useMemo(() => parseSelection(new URLSearchParams(searchParams.toString())), [searchParams]);
  const selection = chain
    ? selectionFromQuery ?? defaultSelection(chain, emphasis === "puts" ? "put" : "call")
    : null;
  const canSubmitReplayOrder = Boolean(selection) && hasValidReplayQuantity && hasValidReplayLimitPrice;
  const pricing = chain ? findPricing(chain, selection) : null;
  const book = usePaperBook(ticker, selection);
  const contract = contractQuery.data ?? null;
  const effectiveHistoryRange = replaySessionQuery.data?.range ?? historyRange;
  const historyQuery = useContractHistory(
    ticker,
    effectiveHistoryRange,
    selection
      ? {
          expiry: selection.expiry,
          strike: selection.strike,
          optionType: selection.optionType,
        }
      : undefined,
    Boolean(chain)
  );

  function replaceParams(next: Record<string, string>) {
    const params = new URLSearchParams(searchParams.toString());
    Object.entries(next).forEach(([key, value]) => params.set(key, value));
    router.replace(`/markets/${ticker}?${params.toString()}`);
  }

  function onSelectOption(nextSelection: { expiry: string; strike: number; optionType: "call" | "put" }) {
    const params = buildSelectionQuery(nextSelection);
    params.set("profile", profile);
    params.set("display", displayMode);
    params.set("emphasis", emphasis);
    router.replace(`/markets/${ticker}?${params.toString()}`);
  }

  async function enterReplayMode() {
    const session = await createReplaySessionMutation.mutateAsync({
      ticker,
      range: historyRange,
    });
    setReplaySessionId(session.session_id);
  }

  async function exitReplayMode() {
    if (!replaySessionId) {
      return;
    }
    await deleteReplaySessionMutation.mutateAsync(replaySessionId);
    setReplaySessionId(null);
  }

  async function submitReplayOrder() {
    if (!replaySessionId || !selection || !hasValidReplayQuantity || !hasValidReplayLimitPrice) {
      return;
    }
    await submitReplayOrderMutation.mutateAsync({
      sessionId: replaySessionId,
      request: {
        ticker,
        option_type: selection.optionType,
        strike: selection.strike,
        expiry: selection.expiry,
        side: replaySide,
        quantity: Math.max(parsedReplayQuantity || 1, 1),
        order_type: replayOrderType,
        limit_price: replayOrderType === "limit" ? parsedReplayLimitPrice : null,
      },
    });
  }

  if (contract?.terminal_supported === false) {
    return (
      <div className="terminal-page">
        <Panel title={contract.title} eyebrow={contract.series_ticker} aside={<Badge tone="warning">Unavailable</Badge>}>
          <div className="terminal-unavailable">
            <p className="terminal-unavailable__body">
              Meridian cannot price this contract in the options terminal yet.
            </p>
            <div className="terminal-unavailable__meta">
              <span>{contract.ticker}</span>
              <span>{contract.terminal_reason ?? "This market is currently unsupported."}</span>
            </div>
            <Link href="/markets" className="market-card__cta">
              Back to markets
            </Link>
          </div>
        </Panel>
      </div>
    );
  }

  if (contractQuery.isLoading && !contract) {
    return <div className="page-message">Loading market...</div>;
  }

  if ((chainQuery.isLoading || (shouldUseLiveStream && !stream.error)) && !chain) {
    return <div className="page-message">Loading live option chain...</div>;
  }

  if (contractQuery.isError) {
    const message = getQueryErrorMessage(contractQuery.error);
    return <div className="page-message">{message === "Contract not found" ? "Market not found." : message}</div>;
  }

  if (chainQuery.isError || stream.error || !chain) {
    return <div className="page-message">{stream.error ?? getQueryErrorMessage(chainQuery.error)}</div>;
  }

  return (
    <div className="terminal-page">
      <section className="terminal-top">
        <div className="terminal-top__copy">
          <div className="terminal-top__eyebrow">{formatMarketTicker(chain.underlying.series_ticker)}</div>
          <h1 className="terminal-top__title">{formatMarketTicker(chain.underlying.ticker)}</h1>
          <p className="terminal-top__body">{chain.underlying.title}</p>
          <div className="terminal-top__meta">
            <span>Spot {formatProbability(chain.underlying.current_price)}</span>
            <span>
              Bid / ask {formatProbability(chain.underlying.bid, "cents")} / {formatProbability(chain.underlying.ask, "cents")}
            </span>
            <span>{formatCompactNumber(chain.underlying.open_interest)} OI</span>
            <span>Updated {formatDateTime(chain.generated_at)}</span>
          </div>
        </div>
        <div className="terminal-top__side">
          <div className="terminal-top__controls">
            <LivePill status={stream.status} />
            <Badge tone="live">{chain.underlying.category}</Badge>
          </div>
          <div className="terminal-top__stats">
            <div className="terminal-stat">
              <span>Resolution</span>
              <strong>{formatDateTime(chain.underlying.resolution_date)}</strong>
            </div>
            <div className="terminal-stat">
              <span>Expiries</span>
              <strong>{chain.expiries.length}</strong>
            </div>
            <div className="terminal-stat">
              <span>Catalysts</span>
              <strong>{(eventsQuery.data ?? chain.events_in_range).length}</strong>
            </div>
          </div>
        </div>
      </section>

      <section className="terminal-controls">
        <MarketTape contracts={contractsQuery.data ?? []} activeTicker={ticker} />
        <Tabs
          value={profile}
          onChange={(next) => {
            updateSettings({ lastProfile: next });
            replaceParams({ profile: next });
          }}
          items={[
            { label: "Trading", value: "trading" },
            { label: "Dashboard", value: "dashboard" }
          ]}
        />
        <Tabs
          value={displayMode}
          onChange={(next) => replaceParams({ display: next })}
          items={[
            { label: "Probability", value: "probability" },
            { label: "Cents", value: "cents" }
          ]}
        />
        <Tabs
          value={emphasis}
          onChange={(next) => replaceParams({ emphasis: next })}
          items={[
            { label: "Balanced", value: "balanced" },
            { label: "Calls", value: "calls" },
            { label: "Puts", value: "puts" }
          ]}
        />
        <Button
          variant={replaySessionQuery.data ? "ghost" : "secondary"}
          onClick={() => void (replaySessionQuery.data ? exitReplayMode() : enterReplayMode())}
        >
          {replaySessionQuery.data ? "Exit Replay Mode" : "Enter Replay Mode"}
        </Button>
      </section>

      {replaySessionQuery.data ? (
        <Panel
          title="Replay Mode"
          eyebrow="Historical Sandbox"
          aside={<Badge tone="warning">Live paper account is isolated</Badge>}
        >
          <div className="ticket__context">
            Historical playback is active from {formatDateTime(replaySessionQuery.data.window_start)} to{" "}
            {formatDateTime(replaySessionQuery.data.window_end)}. Replay orders, fills, and P&amp;L stay inside this
            session and never touch the live paper portfolio.
          </div>
        </Panel>
      ) : null}

      <section className="terminal-grid">
        <aside className="terminal-grid__left">
          <Panel title="Market Selector" eyebrow="Tracked Contracts">
            <div className="market-selector">
              {(contractsQuery.data ?? []).map((contract) => (
                <Link
                  key={contract.ticker}
                  href={`/markets/${contract.ticker}?profile=${profile}`}
                  className={`market-selector__item ${contract.ticker === ticker ? "market-selector__item--active" : ""}`}
                >
                  <span>{formatMarketTicker(contract.series_ticker)}</span>
                  <strong>{formatProbability(contract.current_price)}</strong>
                </Link>
              ))}
            </div>
          </Panel>
          <EventTimeline events={eventsQuery.data ?? chain.events_in_range} expiries={chain.expiries} />
        </aside>

        <section className="terminal-grid__center">
          <ExpiryStrip
            chain={chain}
            selection={selection}
            onSelectExpiry={(expiry) => {
              const nextStrike = selection?.strike ?? chain.strikes[0];
              const nextType = selection?.optionType ?? "call";
              onSelectOption({ expiry, strike: nextStrike, optionType: nextType });
            }}
          />
          <OptionChainTable
            chain={chain}
            selection={selection}
            onSelect={onSelectOption}
            displayMode={displayMode}
            emphasis={emphasis}
          />
        </section>

        <aside className="terminal-grid__right">
          <UnderlyingOrderbookPanel ticker={ticker} />
          <QuoteLadder pricing={pricing} book={book.book} />
          {replaySessionQuery.data ? (
            <>
              <Panel title="Replay Order Ticket" eyebrow="Historical Execution">
                <div className="settings-form">
                  <label className="settings-form__field">
                    <span>Side</span>
                    <Select value={replaySide} onChange={(event) => setReplaySide(event.target.value as "buy" | "sell")}>
                      <option value="buy">Buy</option>
                      <option value="sell">Sell</option>
                    </Select>
                  </label>
                  <label className="settings-form__field">
                    <span>Order type</span>
                    <Select
                      value={replayOrderType}
                      onChange={(event) => setReplayOrderType(event.target.value as "market" | "limit")}
                    >
                      <option value="market">Market</option>
                      <option value="limit">Limit</option>
                    </Select>
                  </label>
                  <label className="settings-form__field">
                    <span>Quantity</span>
                    <Input value={replayQuantity} onChange={(event) => setReplayQuantity(event.target.value)} />
                  </label>
                  {replayOrderType === "limit" ? (
                    <label className="settings-form__field">
                      <span>Limit price</span>
                      <Input value={replayLimitPrice} onChange={(event) => setReplayLimitPrice(event.target.value)} />
                    </label>
                  ) : null}
                  <div className="settings-form__actions">
                    <Button onClick={() => void submitReplayOrder()} disabled={!canSubmitReplayOrder || submitReplayOrderMutation.isPending}>
                      {submitReplayOrderMutation.isPending ? "Submitting..." : "Submit Replay Order"}
                    </Button>
                  </div>
                </div>
              </Panel>
              <Panel title="Replay Blotter" eyebrow="Orders + Fills">
                <div className="list-table">
                  {replaySessionQuery.data.recent_orders.length ? null : <div className="empty-state">No replay orders yet.</div>}
                  {replaySessionQuery.data.recent_orders.map((order) => (
                    <div key={order.order_id} className="list-table__row list-table__row--static">
                      <div>
                        <div className="list-table__title">
                          {order.side.toUpperCase()} {order.option_type.toUpperCase()} {formatProbability(order.strike, "cents")}
                        </div>
                        <div className="list-table__meta">
                          {order.status} x{order.quantity} at {formatDateTime(order.updated_at)}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </Panel>
              <Panel title="Replay Portfolio" eyebrow="Sandbox State">
                <div className="ticket__preview">
                  <div>
                    <span>Cash</span>
                    <strong>{formatCompactNumber(replaySessionQuery.data.portfolio.cash)}</strong>
                  </div>
                  <div>
                    <span>Realized P&amp;L</span>
                    <strong>{formatCompactNumber(replaySessionQuery.data.portfolio.realized_pnl)}</strong>
                  </div>
                  <div>
                    <span>Unrealized P&amp;L</span>
                    <strong>{formatCompactNumber(replaySessionQuery.data.portfolio.unrealized_pnl)}</strong>
                  </div>
                  <div>
                    <span>Cursor</span>
                    <strong>{formatDateTime(replaySessionQuery.data.cursor_time)}</strong>
                  </div>
                </div>
                <div className="list-table">
                  {replaySessionQuery.data.portfolio.positions.length ? null : <div className="empty-state">No replay positions yet.</div>}
                  {replaySessionQuery.data.portfolio.positions.map((position) => (
                    <div
                      key={`${position.option.expiry}-${position.option.strike}-${position.option.option_type}`}
                      className="list-table__row list-table__row--static"
                    >
                      <div>
                        <div className="list-table__title">
                          {position.side.toUpperCase()} {position.option.option_type.toUpperCase()}{" "}
                          {formatProbability(position.option.strike, "cents")}
                        </div>
                        <div className="list-table__meta">
                          x{position.quantity} @ {formatProbability(position.avg_entry_price, "cents")}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </Panel>
            </>
          ) : (
            <OrderTicket pricing={pricing} book={book.book} profile={profile} ticker={ticker} />
          )}
          <PayoffDiagram pricing={pricing} />
          <GreeksPanel pricing={pricing} />
          {replaySessionQuery.data ? null : (
            <>
              <TickerBlotter ticker={ticker} portfolio={portfolioQuery.data?.portfolio} />
              <WorkingOrdersPanel orders={ordersQuery.data} compact />
              <Panel title="Portfolio Pulse" eyebrow="Paper Book">
                <div className="ticket__preview">
                  <div>
                    <span>Cash</span>
                    <strong>{formatCompactNumber(portfolioQuery.data?.portfolio.cash ?? 0)}</strong>
                  </div>
                  <div>
                    <span>Daily P&amp;L</span>
                    <strong>{formatCompactNumber(portfolioQuery.data?.daily_pnl ?? 0)}</strong>
                  </div>
                  <div>
                    <span>Available</span>
                    <strong>{formatCompactNumber(portfolioQuery.data?.available_to_trade ?? 0)}</strong>
                  </div>
                </div>
              </Panel>
            </>
          )}
        </aside>
      </section>

      <section className="terminal-bottom">
        <MarketHistoryPanel
          history={historyQuery.data ?? null}
          range={effectiveHistoryRange}
          onRangeChange={(next) => {
            if (replaySessionQuery.data) {
              return;
            }
            setHistoryRange(next);
          }}
          replayMode={Boolean(replaySessionQuery.data)}
          replayCursorTime={replaySessionQuery.data?.cursor_time ?? null}
          onReplaySeek={(timestamp) => {
            if (!replaySessionId) {
              return;
            }
            void seekReplaySessionMutation.mutateAsync({
              sessionId: replaySessionId,
              request: { cursor_time: timestamp },
            });
          }}
        />
        <VolSurfacePanel surface={chain.vol_surface} />
        <Panel title="Meridian Lens" eyebrow="What matters here">
          <div className="analytics-copy">
            <p>
              Probability framing keeps the underlying readable, the hard walls make payoff asymmetry intuitive, and
              the theta inversion badge surfaces where catalyst timing breaks the usual decay story.
            </p>
            <p>
              Reference-price markers flag jump-diffusion overlays without changing the quoted market-making path.
            </p>
          </div>
        </Panel>
      </section>
    </div>
  );
}
