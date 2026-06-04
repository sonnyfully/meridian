import { formatSigned } from "@/lib/format";
import type { PricingResult } from "@/types/api";
import { Panel } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";

export function GreeksPanel({ pricing }: { pricing: PricingResult | null }) {
  if (!pricing) {
    return (
      <Panel title="Greeks" eyebrow="Selection">
        <div className="empty-state">Select an option cell to inspect sensitivity and fill terms.</div>
      </Panel>
    );
  }

  const thetaPositive = pricing.greeks.theta_inverted || pricing.greeks.theta > 0;

  return (
    <Panel title="Greeks" eyebrow={pricing.model_used.replaceAll("_", " ")}>
      <div className="metric-grid">
        <div className="metric metric--default">
          <div className="metric__label">Delta</div>
          <div
            className={cn(
              "metric__value",
              pricing.greeks.delta > 0 && "list-table__value--positive",
              pricing.greeks.delta < 0 && "list-table__value--negative"
            )}
          >
            {formatSigned(pricing.greeks.delta, 3)}
          </div>
        </div>
        <div className="metric metric--default">
          <div className="metric__label">Gamma</div>
          <div className="metric__value">{formatSigned(pricing.greeks.gamma, 3)}</div>
        </div>
        <div className="metric metric--default">
          <div className="metric__label">Vega</div>
          <div className="metric__value">{formatSigned(pricing.greeks.vega, 3)}</div>
        </div>
        <div className={cn("metric", thetaPositive ? "metric--accent" : "metric--default")}>
          <div className="metric__label">Theta</div>
          <div className={cn("metric__value", thetaPositive && "theta-inversion")}>
            {thetaPositive ? <span className="theta-inversion__glyph">↑ </span> : null}
            {formatSigned(pricing.greeks.theta, 3)}
          </div>
        </div>
        <div className="metric metric--default">
          <div className="metric__label">Rho</div>
          <div className="metric__value" style={{ color: "var(--text-muted)", fontSize: "0.94rem" }}>
            {formatSigned(pricing.greeks.rho, 3)}
          </div>
        </div>
      </div>
    </Panel>
  );
}
