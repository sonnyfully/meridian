"use client";

import { useEffect, useRef, useState } from "react";

import { formatDateShort, formatProbability, formatSigned } from "@/lib/format";
import type { CallPutEmphasis, OptionChain, OptionSelection, PriceDisplayMode, PricingResult } from "@/types/api";
import { Badge, Panel } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";

function spreadWidth(spread: number, baseline: number): string {
  const normalized = baseline <= 0 ? 0.2 : spread / baseline;
  const width = Math.max(8, Math.min(100, normalized * 100));
  return `${width}%`;
}

function Cell({
  pricing,
  selected,
  deemphasized,
  inTheMoney,
  onClick,
  displayMode,
  atmSpread
}: {
  pricing: PricingResult;
  selected: boolean;
  deemphasized: boolean;
  inTheMoney: boolean;
  onClick: () => void;
  displayMode: PriceDisplayMode;
  atmSpread: number;
}) {
  const previousQuote = useRef({ bid: pricing.bid, ask: pricing.ask });
  const [flash, setFlash] = useState(false);
  const spread = Math.max(pricing.ask - pricing.bid, 0);
  const thetaPositive = pricing.greeks.theta_inverted || pricing.greeks.theta > 0;

  useEffect(() => {
    if (previousQuote.current.bid === pricing.bid && previousQuote.current.ask === pricing.ask) {
      return;
    }

    previousQuote.current = { bid: pricing.bid, ask: pricing.ask };
    setFlash(true);
    const timer = window.setTimeout(() => setFlash(false), 100);
    return () => window.clearTimeout(timer);
  }, [pricing.ask, pricing.bid]);

  return (
    <button
      type="button"
      className={cn(
        "chain-cell",
        selected && "chain-cell--selected",
        deemphasized && "chain-cell--dim",
        inTheMoney && "chain-cell--itm",
        flash && "chain-cell--flash"
      )}
      onClick={onClick}
    >
      <div className="chain-cell__inner">
        <div className="chain-cell__quotes">
          <div className="chain-cell__price-row">
            <span className="chain-cell__price">{formatProbability(pricing.price, displayMode)}</span>
          </div>
          <div className="chain-cell__quote-row">
            <span className="chain-cell__quote-label">Bid</span>
            <span>{formatProbability(pricing.bid, "cents")}</span>
            <span className="chain-cell__quote-label">Ask</span>
            <span>{formatProbability(pricing.ask, "cents")}</span>
          </div>
          <div className="chain-cell__spread">
            <span className="chain-cell__quote-label">Spr</span>
            <div className="chain-cell__spread-track" aria-hidden="true">
              <div className="chain-cell__spread-fill" style={{ width: spreadWidth(spread, atmSpread) }} />
            </div>
            <span>{formatProbability(spread, "cents")}</span>
          </div>
        </div>
        <div className="chain-cell__greeks">
          <div className="chain-cell__delta">
            <span className="chain-cell__greek-label">Delta</span>
            <span
              className={cn(
                "chain-cell__delta-value",
                pricing.greeks.delta > 0 && "list-table__value--positive",
                pricing.greeks.delta < 0 && "list-table__value--negative"
              )}
            >
              {formatSigned(pricing.greeks.delta, 2)}
            </span>
          </div>
          <div className="chain-cell__greek-grid">
            <span className="chain-cell__greek">
              <span className="chain-cell__greek-label">Gamma</span>
              <span>{formatSigned(pricing.greeks.gamma, 3)}</span>
            </span>
            <span className="chain-cell__greek">
              <span className="chain-cell__greek-label">Vega</span>
              <span>{formatSigned(pricing.greeks.vega, 3)}</span>
            </span>
            <span className={cn("chain-cell__greek", thetaPositive && "chain-cell__theta--positive")}>
              <span className="chain-cell__greek-label">Theta</span>
              <span>
                {thetaPositive ? <span className="chain-cell__theta-glyph">↑ </span> : null}
                {formatSigned(pricing.greeks.theta, 3)}
              </span>
            </span>
            <span className="chain-cell__rho">
              <span className="chain-cell__rho-label">Rho</span>
              <span>{formatSigned(pricing.greeks.rho, 3)}</span>
            </span>
          </div>
          {pricing.reference_price != null ? (
            <div className="chain-cell__reference">
              <Badge tone="warning">Ref</Badge>
            </div>
          ) : null}
        </div>
      </div>
    </button>
  );
}

export function OptionChainTable({
  chain,
  selection,
  onSelect,
  displayMode,
  emphasis
}: {
  chain: OptionChain;
  selection: OptionSelection | null;
  onSelect: (selection: OptionSelection) => void;
  displayMode: PriceDisplayMode;
  emphasis: CallPutEmphasis;
}) {
  const atmIndex = chain.strikes.reduce((closestIndex, strike, index, strikes) => {
    const closestDistance = Math.abs(strikes[closestIndex] - chain.underlying.current_price);
    const distance = Math.abs(strike - chain.underlying.current_price);
    return distance < closestDistance ? index : closestIndex;
  }, 0);

  return (
    <Panel title="Option Chain" eyebrow="Calls · Strike · Puts">
      <div className="chain-stack">
        {chain.expiries.map((expiry, expiryIndex) => {
          const callAtmSpread = Math.max(
            chain.calls[expiryIndex]?.[atmIndex]?.ask - chain.calls[expiryIndex]?.[atmIndex]?.bid,
            0.001
          );
          const putAtmSpread = Math.max(
            chain.puts[expiryIndex]?.[atmIndex]?.ask - chain.puts[expiryIndex]?.[atmIndex]?.bid,
            0.001
          );

          return (
            <section key={expiry} className="expiry-block">
              <div className="expiry-block__header">
                <h3>{formatDateShort(expiry)}</h3>
                <span>{chain.calls[expiryIndex]?.[atmIndex]?.option.lifecycle_phase ?? "phase"}</span>
              </div>
              <div className="expiry-table">
                <div className="expiry-table__head expiry-table__head--row">
                  <div>Call quotes + Greeks</div>
                  <div>Strike</div>
                  <div>Put quotes + Greeks</div>
                </div>
                {chain.strikes.map((strike, strikeIndex) => {
                  const call = chain.calls[expiryIndex][strikeIndex];
                  const put = chain.puts[expiryIndex][strikeIndex];
                  const callInTheMoney = chain.underlying.current_price > strike;
                  const putInTheMoney = chain.underlying.current_price < strike;
                  const isAtm = strikeIndex === atmIndex;

                  return (
                    <div
                      className={cn(
                        "expiry-table__row",
                        strikeIndex % 2 === 1 && "expiry-table__row--alt",
                        isAtm && "expiry-table__row--atm"
                      )}
                      key={`${expiry}-${strike}`}
                    >
                      <Cell
                        pricing={call}
                        displayMode={displayMode}
                        atmSpread={callAtmSpread}
                        inTheMoney={callInTheMoney}
                        selected={
                          selection?.expiry === expiry &&
                          selection.strike === strike &&
                          selection.optionType === "call"
                        }
                        deemphasized={emphasis === "puts"}
                        onClick={() => onSelect({ expiry, strike, optionType: "call" })}
                      />
                      <div className="expiry-table__strike">{formatProbability(strike)}</div>
                      <Cell
                        pricing={put}
                        displayMode={displayMode}
                        atmSpread={putAtmSpread}
                        inTheMoney={putInTheMoney}
                        selected={
                          selection?.expiry === expiry &&
                          selection.strike === strike &&
                          selection.optionType === "put"
                        }
                        deemphasized={emphasis === "calls"}
                        onClick={() => onSelect({ expiry, strike, optionType: "put" })}
                      />
                    </div>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </Panel>
  );
}
