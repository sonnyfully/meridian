"use client";

import { useEffect, useMemo, useState } from "react";
import { scaleLinear } from "@visx/scale";

import { usePaperPortfolio } from "@/hooks/usePaperPortfolio";
import { usePaperRisk } from "@/hooks/usePaperRisk";
import { usePaperRiskWhatIf } from "@/hooks/usePaperRiskWhatIf";
import { formatCompactNumber, formatDateTime, formatPercent, formatProbability, formatSigned } from "@/lib/format";
import type { ConcentrationSlice, PaperPosition, RiskLimitUsage } from "@/types/api";
import { Badge, Metric, Panel, Select, Button } from "@/components/ui/primitives";

function buildPositionKey(position: PaperPosition): string {
  return [
    position.option.underlying.ticker,
    position.option.expiry,
    position.option.option_type,
    position.option.strike.toFixed(10),
  ].join("|");
}

function RiskGauge({ usage }: { usage: RiskLimitUsage }) {
  const width = 260;
  const height = 12;
  const scale = scaleLinear({
    domain: [0, Math.max(usage.limit, usage.current, 1)],
    range: [0, width]
  });
  const fillWidth = scale(usage.current);
  const limitX = scale(usage.limit);

  return (
    <div className="risk-gauge">
      <div className="risk-gauge__header">
        <span>{usage.label}</span>
        <strong>{formatPercent(usage.utilization)}</strong>
      </div>
      <svg className="chart" viewBox={`0 0 ${width} ${height + 10}`} aria-label={usage.label}>
        <rect x={0} y={6} width={width} height={height} rx={6} className="risk-gauge__track" />
        <rect x={0} y={6} width={fillWidth} height={height} rx={6} className="risk-gauge__fill" />
        <line x1={limitX} x2={limitX} y1={2} y2={height + 10} className="risk-gauge__limit" />
      </svg>
      <div className="risk-gauge__meta">
        <span>
          Current {formatCompactNumber(usage.current)} / Limit {formatCompactNumber(usage.limit)}
        </span>
        <Badge tone={usage.breached ? "negative" : "accent"}>{usage.breached ? "Breached" : "Within Limit"}</Badge>
      </div>
    </div>
  );
}

function ConcentrationList({
  title,
  eyebrow,
  items,
  selectedLabel,
  onSelect,
}: {
  title: string;
  eyebrow: string;
  items: ConcentrationSlice[];
  selectedLabel?: string | null;
  onSelect?: (label: string) => void;
}) {
  return (
    <Panel title={title} eyebrow={eyebrow}>
      <div className="list-table">
        {items.length ? null : <div className="empty-state">No concentration yet.</div>}
        {items.map((item) => (
          <button
            key={item.label}
            type="button"
            className={`list-table__row list-table__row--static risk-row-button ${selectedLabel === item.label ? "risk-row-button--active" : ""}`}
            onClick={() => onSelect?.(item.label)}
          >
            <div>
              <div className="list-table__title">{item.label}</div>
              <div className="list-table__meta">Limit {formatPercent(item.limit)}</div>
            </div>
            <div className="list-table__value">{formatPercent(item.value)}</div>
          </button>
        ))}
      </div>
    </Panel>
  );
}

export function RiskDashboard() {
  const riskQuery = usePaperRisk();
  const portfolioQuery = usePaperPortfolio();
  const portfolio = portfolioQuery.data?.portfolio ?? null;

  const underlyings = useMemo(() => {
    if (!portfolio) {
      return [];
    }
    const byTicker = new Map<string, { ticker: string; title: string; currentPrice: number }>();
    portfolio.positions.forEach((position) => {
      if (!byTicker.has(position.option.underlying.ticker)) {
        byTicker.set(position.option.underlying.ticker, {
          ticker: position.option.underlying.ticker,
          title: position.option.underlying.title,
          currentPrice: position.option.underlying.current_price,
        });
      }
    });
    return Array.from(byTicker.values());
  }, [portfolio]);

  const [selectedTicker, setSelectedTicker] = useState<string | null>(null);
  const [shockedMid, setShockedMid] = useState<number | null>(null);
  const [selectedContractKey, setSelectedContractKey] = useState<string | null>(null);

  useEffect(() => {
    if (!underlyings.length) {
      setSelectedTicker(null);
      setShockedMid(null);
      return;
    }
    if (!selectedTicker || !underlyings.some((underlying) => underlying.ticker === selectedTicker)) {
      setSelectedTicker(underlyings[0].ticker);
      setShockedMid(underlyings[0].currentPrice);
    }
  }, [selectedTicker, underlyings]);

  const selectedUnderlying = underlyings.find((underlying) => underlying.ticker === selectedTicker) ?? null;

  useEffect(() => {
    if (selectedUnderlying) {
      setShockedMid(selectedUnderlying.currentPrice);
    }
  }, [selectedUnderlying?.ticker]);

  useEffect(() => {
    if (!riskQuery.data?.concentration_by_contract.length) {
      setSelectedContractKey(null);
      return;
    }
    if (!selectedContractKey || !riskQuery.data.concentration_by_contract.some((item) => item.label === selectedContractKey)) {
      setSelectedContractKey(riskQuery.data.concentration_by_contract[0].label);
    }
  }, [riskQuery.data?.concentration_by_contract, selectedContractKey]);

  const whatIfQuery = usePaperRiskWhatIf(selectedTicker, shockedMid, Boolean(selectedUnderlying));

  if (riskQuery.isLoading) {
    return <div className="page-message">Loading paper risk...</div>;
  }

  if (riskQuery.isError || !riskQuery.data) {
    return <div className="page-message">Unable to load the risk dashboard.</div>;
  }

  const risk = riskQuery.data;
  const whatIf = whatIfQuery.data;
  const newlyBreached = whatIf
    ? whatIf.changes.breached_limit_keys.filter(
        (key) => !whatIf.baseline.limit_usage.some((usage) => usage.key === key && usage.breached)
      )
    : [];
  const contractPositions = (portfolio?.positions ?? []).filter((position) => buildPositionKey(position) === selectedContractKey);

  return (
    <div className="portfolio-page">
      <section className="page-header">
        <div>
          <div className="page-header__eyebrow">Risk Console</div>
          <h1 className="page-header__title">Risk.</h1>
          <p className="page-header__body">Backend-computed portfolio risk, utilization, stress views, and manual what-if analysis.</p>
        </div>
        <div className="page-header__meta">
          <Badge tone="accent">{risk.account_id}</Badge>
          <Badge tone="default">Updated {formatDateTime(risk.updated_at)}</Badge>
        </div>
      </section>

      {risk.warnings.length ? (
        <Panel title="Warnings" eyebrow="Portfolio State">
          <div className="warning-stack">
            {risk.warnings.map((warning) => (
              <Badge key={warning} tone="warning">
                {warning}
              </Badge>
            ))}
          </div>
        </Panel>
      ) : null}

      <section className="summary-grid">
        <Metric label="Equity" value={formatCompactNumber(risk.equity)} />
        <Metric label="Cash" value={formatCompactNumber(risk.cash)} />
        <Metric label="Reserved Margin" value={formatCompactNumber(risk.reserved_margin)} />
        <Metric label="Order Holds" value={formatCompactNumber(risk.reserved_order_cash + risk.reserved_order_margin)} />
        <Metric label="Capital Committed" value={formatCompactNumber(risk.capital_committed)} />
        <Metric label="Capital Utilization" value={formatPercent(risk.capital_utilization)} />
        <Metric label="Available To Trade" value={formatCompactNumber(risk.available_to_trade)} />
      </section>

      <section className="summary-grid">
        <Metric label="Delta" value={formatSigned(risk.aggregate_delta, 2)} />
        <Metric label="Gamma" value={formatSigned(risk.aggregate_gamma, 2)} />
        <Metric label="Vega" value={formatSigned(risk.aggregate_vega, 2)} />
        <Metric label="Theta" value={formatSigned(risk.aggregate_theta, 2)} tone={risk.aggregate_theta > 0 ? "accent" : "default"} />
      </section>

      <div className="risk-grid">
        <Panel title="Manual What-If" eyebrow="Single Underlying Shock">
          {selectedUnderlying ? (
            <div className="risk-whatif">
              <label className="settings-form__field">
                <span>Underlying</span>
                <Select value={selectedUnderlying.ticker} onChange={(event) => setSelectedTicker(event.target.value)}>
                  {underlyings.map((underlying) => (
                    <option key={underlying.ticker} value={underlying.ticker}>
                      {underlying.title}
                    </option>
                  ))}
                </Select>
              </label>
              <div className="risk-whatif__slider">
                <div className="risk-whatif__slider-copy">
                  <span>Shock mid</span>
                  <strong>{shockedMid == null ? "--" : formatProbability(shockedMid, "cents")}</strong>
                </div>
                <input
                  type="range"
                  min="0.01"
                  max="0.99"
                  step="0.01"
                  value={shockedMid ?? selectedUnderlying.currentPrice}
                  onChange={(event) => setShockedMid(Number(event.target.value))}
                />
                <div className="risk-whatif__slider-meta">
                  <span>Live {formatProbability(selectedUnderlying.currentPrice, "cents")}</span>
                  <Button variant="ghost" onClick={() => setShockedMid(selectedUnderlying.currentPrice)}>
                    Reset to live
                  </Button>
                </div>
              </div>
              {whatIfQuery.isError ? <div className="ticket__error">Unable to compute the what-if scenario.</div> : null}
              <section className="summary-grid">
                <Metric label="Equity Delta" value={formatSigned(whatIf?.changes.equity ?? 0)} tone={(whatIf?.changes.equity ?? 0) >= 0 ? "positive" : "negative"} />
                <Metric label="P&L Delta" value={formatSigned(whatIf?.changes.unrealized_pnl ?? 0)} tone={(whatIf?.changes.unrealized_pnl ?? 0) >= 0 ? "positive" : "negative"} />
                <Metric label="Delta Shift" value={formatSigned(whatIf?.changes.aggregate_delta ?? 0, 2)} />
                <Metric label="Gamma Shift" value={formatSigned(whatIf?.changes.aggregate_gamma ?? 0, 2)} />
                <Metric label="Vega Shift" value={formatSigned(whatIf?.changes.aggregate_vega ?? 0, 2)} />
                <Metric label="Theta Shift" value={formatSigned(whatIf?.changes.aggregate_theta ?? 0, 2)} />
                <Metric label="Utilization Shift" value={formatSigned(whatIf?.changes.capital_utilization ?? 0, 2)} />
              </section>
              <div className="warning-stack">
                {newlyBreached.length ? (
                  newlyBreached.map((key) => (
                    <Badge key={key} tone="negative">
                      New breach: {key}
                    </Badge>
                  ))
                ) : (
                  <Badge tone="accent">No new limit breaches</Badge>
                )}
              </div>
            </div>
          ) : (
            <div className="empty-state">Hold a position to unlock backend what-if analysis.</div>
          )}
        </Panel>

        <Panel title="Stress Scenarios" eyebrow="Deterministic">
          <div className="list-table">
            {risk.scenarios.map((scenario) => (
              <div key={scenario.key} className="list-table__row list-table__row--static">
                <div>
                  <div className="list-table__title">{scenario.label}</div>
                  <div className="list-table__meta">{scenario.description}</div>
                </div>
                <div className="list-table__meta">Equity {formatCompactNumber(scenario.equity)}</div>
                <div className="list-table__value">{formatSigned(scenario.pnl)}</div>
              </div>
            ))}
          </div>
        </Panel>
      </div>

      <div className="risk-grid">
        <Panel title="Limit Utilization" eyebrow="Configured Risk">
          <div className="risk-gauge-list">
            {risk.limit_usage.map((usage) => (
              <RiskGauge key={usage.key} usage={usage} />
            ))}
          </div>
        </Panel>
        <ConcentrationList
          title="Contract Concentration"
          eyebrow="Marked Notional Share"
          items={risk.concentration_by_contract}
          selectedLabel={selectedContractKey}
          onSelect={setSelectedContractKey}
        />
      </div>

      <div className="risk-grid">
        <ConcentrationList
          title="Category Concentration"
          eyebrow="Marked Notional Share"
          items={risk.concentration_by_category}
        />
        <Panel title="Contract Drilldown" eyebrow="Positions Behind The Slice">
          {contractPositions.length ? (
            <div className="list-table">
              {contractPositions.map((position) => (
                <div key={buildPositionKey(position)} className="list-table__row list-table__row--static">
                  <div>
                    <div className="list-table__title">
                      {position.side} {position.option.option_type.toUpperCase()} {formatProbability(position.option.strike)}
                    </div>
                    <div className="list-table__meta">{position.option.underlying.title}</div>
                  </div>
                  <div className="list-table__meta">Qty {position.quantity}</div>
                  <div className="list-table__value">
                    Entry {formatProbability(position.avg_entry_price, "cents")}
                    {" / "}
                    Mark {position.mark_price == null ? "--" : formatProbability(position.mark_price, "cents")}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">Select a contract concentration row to inspect the contributing position.</div>
          )}
        </Panel>
      </div>
    </div>
  );
}
