"use client";

import { formatDateShort, formatProbability } from "@/lib/format";
import type { OptionChain, OptionSelection } from "@/types/api";
import { Panel } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";

function avg(values: number[]): number {
  if (values.length === 0) {
    return 0;
  }
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function dayDistance(start: string, end: string): string {
  const ms = new Date(end).getTime() - new Date(start).getTime();
  return `${Math.max(0, Math.round(ms / (1000 * 60 * 60 * 24)))}d`;
}

export function ExpiryStrip({
  chain,
  selection,
  onSelectExpiry,
}: {
  chain: OptionChain;
  selection: OptionSelection | null;
  onSelectExpiry: (expiry: string) => void;
}) {
  const selectedExpiry = selection?.expiry ?? chain.expiries[0] ?? "";

  return (
    <Panel title="Term Structure" eyebrow="Expiry Ladder">
      <div className="expiry-strip">
        {chain.expiries.map((expiry, expiryIndex) => {
          const ivRow = chain.vol_surface.implied_vols[expiryIndex] ?? [];
          const callRow = chain.calls[expiryIndex] ?? [];
          const putRow = chain.puts[expiryIndex] ?? [];
          const avgPremium = avg([...callRow, ...putRow].map((pricing) => pricing.price));
          const thetaSignals = [...callRow, ...putRow].filter(
            (pricing) => pricing.greeks.theta_inverted || pricing.greeks.theta > 0,
          ).length;

          return (
            <button
              key={expiry}
              type="button"
              className={cn("expiry-strip__item", selectedExpiry === expiry && "expiry-strip__item--active")}
              onClick={() => onSelectExpiry(expiry)}
            >
              <div className="expiry-strip__top">
                <strong>{formatDateShort(expiry)}</strong>
                <span>{dayDistance(chain.generated_at, expiry)}</span>
              </div>
              <div className="expiry-strip__metric">
                <span>Mean IV</span>
                <strong>{formatProbability(avg(ivRow), "probability")}</strong>
              </div>
              <div className="expiry-strip__metric">
                <span>Mean premium</span>
                <strong>{formatProbability(avgPremium, "cents")}</strong>
              </div>
              <div className="expiry-strip__metric">
                <span>Positive theta</span>
                <strong>{thetaSignals}</strong>
              </div>
            </button>
          );
        })}
      </div>
    </Panel>
  );
}
