"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { useBrowseContracts, useKalshiStatus } from "@/hooks/useLiveMarkets";
import { formatCompactNumber, formatDateShort, formatMarketTicker, formatProbability } from "@/lib/format";
import { Badge, Button, Input, Panel } from "@/components/ui/primitives";
import type { Contract } from "@/types/api";

function uniqueContracts(contracts: Contract[]): Contract[] {
  const seen = new Set<string>();
  return contracts.filter((contract) => {
    if (seen.has(contract.ticker)) {
      return false;
    }
    seen.add(contract.ticker);
    return true;
  });
}

type LiveMarketBrowserProps = {
  includeUnsupported?: boolean;
};

export function LiveMarketBrowser({ includeUnsupported = false }: LiveMarketBrowserProps) {
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [filter, setFilter] = useState("");
  const [tickerInput, setTickerInput] = useState("");
  const browseQuery = useBrowseContracts(cursor, undefined, includeUnsupported);
  const statusQuery = useKalshiStatus();

  useEffect(() => {
    setCursor(undefined);
    setContracts([]);
  }, [includeUnsupported]);

  useEffect(() => {
    if (!browseQuery.data) {
      return;
    }
    setContracts((current) => uniqueContracts([...current, ...browseQuery.data.markets]));
  }, [browseQuery.data]);

  const filteredContracts = useMemo(() => {
    const normalized = filter.trim().toLowerCase();
    if (!normalized) {
      return contracts;
    }
    return contracts.filter((contract) =>
      `${contract.ticker} ${contract.series_ticker} ${contract.title}`.toLowerCase().includes(normalized)
    );
  }, [contracts, filter]);

  const nextCursor = browseQuery.data?.cursor ?? null;
  const status = statusQuery.data;

  return (
    <Panel
      title="Live Kalshi Browser"
      eyebrow="Browse + Open"
      aside={
        status ? (
          <div className="terminal-top__controls">
            <Badge tone={status.auth_configured ? "live" : "warning"}>
              {status.auth_configured ? "Auth ready" : "REST only"}
            </Badge>
            <Badge tone={status.websocket_connected ? "accent" : "default"}>
              {status.websocket_connected ? "Streaming" : "Polling"}
            </Badge>
          </div>
        ) : null
      }
    >
      <div className="settings-form">
        <label className="settings-form__field">
          <span>Filter loaded markets</span>
          <Input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Search title, series, or ticker" />
        </label>
        <label className="settings-form__field">
          <span>Open exact ticker</span>
          <Input
            value={tickerInput}
            onChange={(event) => setTickerInput(event.target.value.toUpperCase())}
            placeholder="KXFEDDECISION-26MAY06"
          />
        </label>
        <div className="settings-form__actions">
          <Link href={`/markets/${tickerInput.trim()}`} className="market-card__cta" aria-disabled={!tickerInput.trim()}>
            Open ticker
          </Link>
          <Button
            variant="secondary"
            disabled={browseQuery.isLoading || !nextCursor}
            onClick={() => setCursor(nextCursor ?? undefined)}
          >
            Load more
          </Button>
        </div>
        {status ? (
          <div className="ticket__preview">
            <div>
              <span>REST</span>
              <strong>{status.rest_base_url}</strong>
            </div>
            <div>
              <span>Subscribed</span>
              <strong>{status.subscribed_tickers.length}</strong>
            </div>
            <div>
              <span>Last update</span>
              <strong>{status.last_message_at ? formatDateShort(status.last_message_at) : "Waiting"}</strong>
            </div>
          </div>
        ) : null}
        <div className="markets-grid">
          {filteredContracts.map((contract) => (
            <Panel
              key={contract.ticker}
              className="market-card market-browser-card"
              eyebrow={formatMarketTicker(contract.series_ticker)}
              title={contract.title}
              titleClassName="market-browser-card__title"
              titleProps={{ title: contract.title }}
              aside={
                contract.terminal_supported ? (
                  <Badge tone="accent">{contract.category}</Badge>
                ) : (
                  <Badge tone="warning">Unavailable</Badge>
                )
              }
            >
              <div className="market-card__metrics">
                <div>
                  <div className="market-card__label">Probability</div>
                  <div className="market-card__price">{formatProbability(contract.current_price)}</div>
                </div>
                <div>
                  <div className="market-card__label">Bid / Ask</div>
                  <div className="market-card__value">
                    {formatProbability(contract.bid, "cents")} / {formatProbability(contract.ask, "cents")}
                  </div>
                </div>
                <div>
                  <div className="market-card__label">24h Vol</div>
                  <div className="market-card__value">{formatCompactNumber(contract.volume_24h)}</div>
                </div>
              </div>
              <div className="market-card__footer">
                <div className="market-card__facts">
                  <span>{contract.ticker}</span>
                  <span>Resolves {formatDateShort(contract.resolution_date)}</span>
                  {!contract.terminal_supported && contract.terminal_reason ? (
                    <span className="market-browser-card__reason">{contract.terminal_reason}</span>
                  ) : null}
                </div>
                {contract.terminal_supported ? (
                  <Link href={`/markets/${contract.ticker}`} className="market-card__cta">
                    Open terminal
                  </Link>
                ) : (
                  <span
                    className="market-card__cta market-card__cta--disabled"
                    aria-disabled="true"
                    title={contract.terminal_reason ?? "This market is unavailable in the terminal."}
                  >
                    Unavailable
                  </span>
                )}
              </div>
            </Panel>
          ))}
        </div>
      </div>
    </Panel>
  );
}
