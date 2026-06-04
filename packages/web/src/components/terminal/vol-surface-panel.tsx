"use client";

import { Group } from "@visx/group";
import { scaleLinear } from "@visx/scale";
import { LinePath } from "@visx/shape";

import { formatProbability } from "@/lib/format";
import type { VolSurfaceSnapshot } from "@/types/api";
import { Panel } from "@/components/ui/primitives";

function heatColor(value: number, min: number, max: number) {
  const normalized = max === min ? 0.5 : (value - min) / (max - min);
  const alpha = 0.14 + normalized * 0.52;
  return `rgba(15, 23, 42, ${alpha.toFixed(3)})`;
}

export function VolSurfacePanel({
  surface
}: {
  surface: VolSurfaceSnapshot;
}) {
  const smile = surface.implied_vols[0] ?? [];
  const width = 320;
  const height = 140;
  const flat = surface.implied_vols.flat();
  const min = Math.min(...flat);
  const max = Math.max(...flat);
  const xScale = scaleLinear({
    domain: [0, Math.max(1, surface.strikes.length - 1)],
    range: [24, width - 20]
  });
  const yScale = scaleLinear({
    domain: [Math.min(...smile, 0), Math.max(...smile, 0.01)],
    range: [height - 28, 16]
  });

  return (
    <Panel
      title="Vol Surface"
      eyebrow="Heatmap + Smile Slice"
      aside={
        <div className="surface-status">
          <span>{surface.butterfly_ok ? "Butterfly OK" : "Butterfly flagged"}</span>
          <span>{surface.calendar_ok ? "Calendar OK" : "Calendar inverted"}</span>
        </div>
      }
    >
      <div className="surface-grid">
        <div>
          <div className="heatmap">
            {surface.implied_vols.map((row, rowIndex) =>
              row.map((value, columnIndex) => (
                <div
                  key={`${rowIndex}-${columnIndex}`}
                  className="heatmap__cell"
                  style={{ background: heatColor(value, min, max) }}
                  title={`${formatProbability(surface.strikes[columnIndex])} | ${rowIndex + 1} tenor | ${formatProbability(value)}`}
                />
              ))
            )}
          </div>
          <div className="surface-grid__labels">
            <span>{formatProbability(surface.strikes[0] ?? 0)}</span>
            <span>{formatProbability(surface.strikes[Math.floor(surface.strikes.length / 2)] ?? 0)}</span>
            <span>{formatProbability(surface.strikes[surface.strikes.length - 1] ?? 0)}</span>
          </div>
        </div>
        <svg viewBox={`0 0 ${width} ${height}`} className="chart">
          <rect width={width} height={height} className="chart__bg" />
          <line x1={24} x2={width - 20} y1={height - 28} y2={height - 28} className="chart__guide" />
          <line x1={24} x2={24} y1={16} y2={height - 28} className="chart__guide" />
          <Group>
            <LinePath
              data={smile.map((value, index) => ({ x: index, y: value }))}
              x={(point) => xScale(point.x)}
              y={(point) => yScale(point.y)}
              className="chart__line chart__line--accent"
            />
          </Group>
          <text x={24} y={height - 10} className="chart__label">
            Strike
          </text>
          <text x={24} y={12} className="chart__label">
            IV
          </text>
          <text x={width - 20} y={height - 10} textAnchor="end" className="chart__label">
            {formatProbability(surface.strikes[surface.strikes.length - 1] ?? 0)}
          </text>
        </svg>
      </div>
    </Panel>
  );
}
