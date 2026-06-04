import { Badge, LivePill } from "@/components/ui/primitives";

export function MarketHero({ trackedCount }: { trackedCount: number }) {
  return (
    <section className="hero">
      <div className="hero__copy">
        <div className="hero__eyebrow">Meridian Markets</div>
        <h1 className="hero__title">Watchlist.</h1>
        <p className="hero__body">
          Live or simulated contracts staged for volatility surfaces, option chains, and paper execution.
        </p>
        <div className="hero__actions">
          <Badge tone="default">Probability-first</Badge>
          <LivePill status="live" label="Live pricing" />
        </div>
      </div>
      <div className="hero__stats">
        <div className="hero-stat">
          <span className="hero-stat__label">Tracked markets</span>
          <strong className="hero-stat__value">{trackedCount}</strong>
        </div>
        <div className="hero-stat">
          <span className="hero-stat__label">Surfaces</span>
          <strong className="hero-stat__value">Trading + Dashboard</strong>
        </div>
        <div className="hero-stat">
          <span className="hero-stat__label">Workflow</span>
          <strong className="hero-stat__value">Watchlist, chain, execution</strong>
        </div>
      </div>
    </section>
  );
}
