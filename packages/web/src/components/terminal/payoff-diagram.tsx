"use client";

import { Group } from "@visx/group";
import { scaleLinear } from "@visx/scale";
import { LinePath } from "@visx/shape";

import type { PricingResult } from "@/types/api";
import { formatProbability } from "@/lib/format";
import { Panel } from "@/components/ui/primitives";

function buildPoints(pricing: PricingResult) {
  const samples = Array.from({ length: 41 }, (_, index) => index / 40);
  return samples.map((terminalProbability) => {
    const intrinsic =
      pricing.option.option_type === "call"
        ? Math.max(terminalProbability - pricing.option.strike, 0)
        : Math.max(pricing.option.strike - terminalProbability, 0);
    const signedPayoff = intrinsic - pricing.ask;
    return {
      x: terminalProbability,
      y: signedPayoff
    };
  });
}

export function PayoffDiagram({ pricing }: { pricing: PricingResult | null }) {
  if (!pricing) {
    return (
      <Panel title="Payoff" eyebrow="Bounded Walls">
        <div className="empty-state">The bounded payoff profile appears once you select a call or put.</div>
      </Panel>
    );
  }

  const width = 320;
  const height = 170;
  const margin = { top: 14, right: 16, bottom: 28, left: 16 };
  const points = buildPoints(pricing);
  const xScale = scaleLinear({
    domain: [0, 1],
    range: [margin.left, width - margin.right]
  });
  const yValues = points.map((point) => point.y);
  const yScale = scaleLinear({
    domain: [Math.min(...yValues) - 0.02, Math.max(...yValues) + 0.02],
    range: [height - margin.bottom, margin.top]
  });

  return (
    <Panel title="Payoff" eyebrow="Bounded Walls">
      <svg width="100%" viewBox={`0 0 ${width} ${height}`} className="chart">
        <rect x={0} y={0} width={width} height={height} className="chart__bg" />
        <line x1={xScale(0)} x2={xScale(1)} y1={yScale(0)} y2={yScale(0)} className="chart__axis" />
        <line
          x1={xScale(pricing.option.strike)}
          x2={xScale(pricing.option.strike)}
          y1={margin.top}
          y2={height - margin.bottom}
          className="chart__guide"
        />
        <Group>
          <LinePath
            data={points}
            x={(point) => xScale(point.x)}
            y={(point) => yScale(point.y)}
            className="chart__line"
          />
        </Group>
        <text x={margin.left} y={height - 8} className="chart__label">
          0%
        </text>
        <text x={width / 2 - 16} y={height - 8} className="chart__label">
          Strike {formatProbability(pricing.option.strike)}
        </text>
        <text x={width - 36} y={height - 8} className="chart__label">
          100%
        </text>
      </svg>
    </Panel>
  );
}
