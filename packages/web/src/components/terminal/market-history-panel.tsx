"use client";

import { useEffect, useMemo, useState } from "react";

import { Group } from "@visx/group";
import { scaleLinear } from "@visx/scale";
import { LinePath } from "@visx/shape";

import { formatCompactNumber, formatDateTime, formatPercent, formatProbability, formatSigned } from "@/lib/format";
import type { ContractHistoryResponse, HistoryPoint } from "@/types/api";
import { Button, Panel, Tabs } from "@/components/ui/primitives";

type HistoryMode = "underlying" | "selected";

function pointAt(points: HistoryPoint[], index: number): HistoryPoint | null {
  return points.length ? points[Math.min(index, points.length - 1)] : null;
}

export function MarketHistoryPanel({
  history,
  range,
  onRangeChange,
  replayCursorTime,
  replayMode = false,
  onReplaySeek,
}: {
  history: ContractHistoryResponse | null;
  range: "1h" | "4h" | "1d" | "1w";
  onRangeChange: (range: "1h" | "4h" | "1d" | "1w") => void;
  replayCursorTime?: string | null;
  replayMode?: boolean;
  onReplaySeek?: (timestamp: string) => void;
}) {
  const width = 640;
  const height = 220;
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState<1 | 2 | 4>(1);
  const [historyMode, setHistoryMode] = useState<HistoryMode>("underlying");
  const [localActiveIndex, setLocalActiveIndex] = useState(0);

  const selected = history?.selected_option ?? null;
  const selectedModeAvailable = selected !== null;

  useEffect(() => {
    if (!selectedModeAvailable && historyMode === "selected") {
      setHistoryMode("underlying");
    }
  }, [historyMode, selectedModeAvailable]);

  const activeMode = historyMode === "selected" && selectedModeAvailable ? "selected" : "underlying";
  const timeline = useMemo(() => {
    if (!history) {
      return [];
    }
    const source =
      activeMode === "selected"
        ? selected?.mark.map((point) => point.timestamp) ?? []
        : [...history.underlying.map((point) => point.timestamp), ...history.atm_iv.map((point) => point.timestamp)];
    return Array.from(new Set(source)).sort();
  }, [activeMode, history, selected]);
  const pointCount = Math.max(timeline.length, 1);

  useEffect(() => {
    setIsPlaying(false);
    setLocalActiveIndex(Math.max(pointCount - 1, 0));
  }, [history?.ticker, pointCount, range, activeMode]);

  const controlledIndex = useMemo(() => {
    if (!replayMode || !replayCursorTime || timeline.length === 0) {
      return null;
    }
    const index = timeline.findIndex((timestamp) => timestamp >= replayCursorTime);
    return index >= 0 ? index : timeline.length - 1;
  }, [replayCursorTime, replayMode, timeline]);

  const activeIndex = controlledIndex ?? Math.min(localActiveIndex, Math.max(pointCount - 1, 0));
  const activeTimestamp = timeline[activeIndex] ?? null;

  useEffect(() => {
    if (!isPlaying || pointCount <= 1) {
      return;
    }
    const timer = window.setInterval(() => {
      const nextIndex = Math.min(activeIndex + 1, pointCount - 1);
      if (nextIndex === activeIndex) {
        setIsPlaying(false);
        return;
      }
      const nextTimestamp = timeline[nextIndex];
      if (replayMode && nextTimestamp && onReplaySeek) {
        onReplaySeek(nextTimestamp);
        return;
      }
      setLocalActiveIndex(nextIndex);
    }, Math.max(900 / playbackSpeed, 150));
    return () => window.clearInterval(timer);
  }, [activeIndex, isPlaying, onReplaySeek, playbackSpeed, pointCount, replayMode, timeline]);

  const viewPoints = activeMode === "selected"
    ? {
        primary: selected?.mark ?? [],
        secondary: selected?.mid ?? [],
        tertiary: selected?.bid ?? [],
        quaternary: selected?.ask ?? [],
      }
    : {
        primary: history?.underlying ?? [],
        secondary: history?.atm_iv ?? [],
        tertiary: [],
        quaternary: [],
      };

  const primarySeries = viewPoints.primary.map((point, index) => ({ x: index, y: point.value }));
  const secondarySeries = viewPoints.secondary.map((point, index) => ({ x: index, y: point.value }));
  const tertiarySeries = viewPoints.tertiary.map((point, index) => ({ x: index, y: point.value }));
  const quaternarySeries = viewPoints.quaternary.map((point, index) => ({ x: index, y: point.value }));
  const allValues = [
    ...viewPoints.primary.map((point) => point.value),
    ...viewPoints.secondary.map((point) => point.value),
    ...viewPoints.tertiary.map((point) => point.value),
    ...viewPoints.quaternary.map((point) => point.value),
  ];
  const minValue = allValues.length ? Math.min(...allValues) : 0;
  const maxValue = allValues.length ? Math.max(...allValues) : 1;
  const xScale = scaleLinear({
    domain: [0, Math.max(pointCount - 1, 1)],
    range: [20, width - 20],
  });
  const yScale = scaleLinear({
    domain: [Math.min(minValue, 0), Math.max(maxValue, 1)],
    range: [height - 28, 16],
  });
  const replayX = xScale(Math.min(activeIndex, Math.max(pointCount - 1, 0)));

  const activePrimary = pointAt(viewPoints.primary, activeIndex);
  const activeSecondary = pointAt(viewPoints.secondary, activeIndex);
  const activeTertiary = pointAt(viewPoints.tertiary, activeIndex);
  const activeQuaternary = pointAt(viewPoints.quaternary, activeIndex);
  const activeDelta = pointAt(selected?.delta ?? [], activeIndex);
  const activeTheta = pointAt(selected?.theta ?? [], activeIndex);
  const activeVega = pointAt(selected?.vega ?? [], activeIndex);
  const activeIv = pointAt(selected?.implied_vol ?? [], activeIndex);

  function jumpToLatest() {
    setIsPlaying(false);
    const latestIndex = Math.max(pointCount - 1, 0);
    const latestTimestamp = timeline[latestIndex];
    if (replayMode && latestTimestamp && onReplaySeek) {
      onReplaySeek(latestTimestamp);
      return;
    }
    setLocalActiveIndex(latestIndex);
  }

  return (
    <Panel
      title="Market History"
      eyebrow={activeMode === "selected" ? "Selected Option Replay" : "Underlying + ATM IV"}
      aside={
        <div className="terminal-top__controls">
          <Tabs
            value={activeMode}
            onChange={(next) => setHistoryMode(next as HistoryMode)}
            items={[
              { label: "Underlying", value: "underlying" },
              ...(selectedModeAvailable ? [{ label: "Selected", value: "selected" }] : []),
            ]}
          />
          <Tabs
            value={range}
            onChange={onRangeChange}
            items={[
              { label: "1H", value: "1h" },
              { label: "4H", value: "4h" },
              { label: "1D", value: "1d" },
              { label: "1W", value: "1w" },
            ]}
          />
          <Tabs
            value={String(playbackSpeed)}
            onChange={(next) => setPlaybackSpeed(Number(next) as 1 | 2 | 4)}
            items={[
              { label: "1x", value: "1" },
              { label: "2x", value: "2" },
              { label: "4x", value: "4" },
            ]}
          />
        </div>
      }
    >
      {history && (viewPoints.primary.length || viewPoints.secondary.length) ? (
        <>
          <div className="settings-form__actions">
            <Button variant="secondary" onClick={() => setIsPlaying((current) => !current)}>
              {isPlaying ? "Pause Replay" : "Play Replay"}
            </Button>
            <Button variant="ghost" onClick={jumpToLatest}>
              Jump to Latest
            </Button>
          </div>
          <svg viewBox={`0 0 ${width} ${height}`} className="chart">
            <rect width={width} height={height} className="chart__bg" />
            <line x1={20} x2={width - 20} y1={height - 28} y2={height - 28} className="chart__axis" />
            <Group>
              {history.catalysts.map((marker) => {
                const index = timeline.findIndex((timestamp) => timestamp >= marker.event_time);
                if (index < 0) {
                  return null;
                }
                const x = xScale(index);
                return <line key={`${marker.name}-${marker.event_time}`} x1={x} x2={x} y1={16} y2={height - 28} className="chart__guide" />;
              })}
              <LinePath data={primarySeries} x={(point) => xScale(point.x)} y={(point) => yScale(point.y)} className="chart__line" />
              <LinePath
                data={secondarySeries}
                x={(point) => xScale(point.x)}
                y={(point) => yScale(point.y)}
                className="chart__line chart__line--accent chart__line--secondary"
              />
              {activeMode === "selected" ? (
                <>
                  <LinePath
                    data={tertiarySeries}
                    x={(point) => xScale(point.x)}
                    y={(point) => yScale(point.y)}
                    className="chart__line chart__line--secondary"
                  />
                  <LinePath
                    data={quaternarySeries}
                    x={(point) => xScale(point.x)}
                    y={(point) => yScale(point.y)}
                    className="chart__line chart__line--accent"
                  />
                </>
              ) : null}
              <line x1={replayX} x2={replayX} y1={16} y2={height - 28} className="chart__guide" />
            </Group>
          </svg>
          <label className="settings-form__field">
            <span>Replay scrubber</span>
            <input
              type="range"
              min="0"
              max={String(Math.max(pointCount - 1, 0))}
              step="1"
              value={Math.min(activeIndex, Math.max(pointCount - 1, 0))}
              onChange={(event) => {
                setIsPlaying(false);
                const nextIndex = Number(event.target.value);
                const nextTimestamp = timeline[nextIndex];
                if (replayMode && nextTimestamp && onReplaySeek) {
                  onReplaySeek(nextTimestamp);
                  return;
                }
                setLocalActiveIndex(nextIndex);
              }}
            />
          </label>
          {activeMode === "selected" ? (
            <div className="ticket__preview">
              <div>
                <span>Mark</span>
                <strong>{activePrimary ? formatProbability(activePrimary.value, "cents") : "n/a"}</strong>
              </div>
              <div>
                <span>Mid</span>
                <strong>{activeSecondary ? formatProbability(activeSecondary.value, "cents") : "n/a"}</strong>
              </div>
              <div>
                <span>Bid / Ask</span>
                <strong>
                  {activeTertiary ? formatProbability(activeTertiary.value, "cents") : "n/a"} /{" "}
                  {activeQuaternary ? formatProbability(activeQuaternary.value, "cents") : "n/a"}
                </strong>
              </div>
              <div>
                <span>Replay Time</span>
                <strong>{activeTimestamp ? formatDateTime(activeTimestamp) : "n/a"}</strong>
              </div>
              <div>
                <span>IV</span>
                <strong>{activeIv ? formatPercent(activeIv.value) : "n/a"}</strong>
              </div>
              <div>
                <span>Delta / Theta / Vega</span>
                <strong>
                  {activeDelta ? formatSigned(activeDelta.value, 2) : "n/a"} /{" "}
                  {activeTheta ? formatSigned(activeTheta.value, 2) : "n/a"} /{" "}
                  {activeVega ? formatSigned(activeVega.value, 2) : "n/a"}
                </strong>
              </div>
            </div>
          ) : (
            <div className="ticket__preview">
              <div>
                <span>Price Points</span>
                <strong>{formatCompactNumber(history.underlying.length)}</strong>
              </div>
              <div>
                <span>ATM IV Points</span>
                <strong>{formatCompactNumber(history.atm_iv.length)}</strong>
              </div>
              <div>
                <span>Catalysts</span>
                <strong>{formatCompactNumber(history.catalysts.length)}</strong>
              </div>
              <div>
                <span>Replay Time</span>
                <strong>{activeTimestamp ? formatDateTime(activeTimestamp) : "n/a"}</strong>
              </div>
            </div>
          )}
          <div className="ticket__context">
            {activeMode === "selected"
              ? `Selected option replay tracks mark, mid, bid, ask, and Greeks for ${selected?.option.option_type.toUpperCase()} ${formatProbability(selected?.option.strike ?? 0, "cents")}.`
              : `Underlying midpoint is shown in primary blue. ATM implied volatility is shown in the secondary trace.`}
            {" "}
            Replay values:{" "}
            {activePrimary
              ? activeMode === "selected"
                ? formatProbability(activePrimary.value, "cents")
                : formatProbability(activePrimary.value, "cents")
              : "n/a"}
            {activeMode === "underlying" ? ` and ${activeSecondary ? formatPercent(activeSecondary.value) : "n/a"}.` : "."}
          </div>
        </>
      ) : (
        <div className="empty-state">History will appear after the market has produced stored chain recomputes.</div>
      )}
    </Panel>
  );
}
