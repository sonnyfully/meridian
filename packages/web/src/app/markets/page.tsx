"use client";

import { ApiError } from "@/lib/api";
import { MarketHero } from "@/components/markets/market-hero";
import { MarketCard } from "@/components/markets/market-card";
import { LiveMarketBrowser } from "@/components/markets/live-market-browser";
import { MarketOverview } from "@/components/markets/market-overview";
import { MarketTape } from "@/components/markets/market-tape";
import { useContracts } from "@/hooks/useContracts";

function getContractsErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "Unable to load tracked contracts from the Meridian API.";
}

export default function MarketsPage() {
  const contractsQuery = useContracts();

  if (contractsQuery.isLoading) {
    return <div className="page-message">Loading tracked markets...</div>;
  }

  if (contractsQuery.isError || !contractsQuery.data) {
    return <div className="page-message">{getContractsErrorMessage(contractsQuery.error)}</div>;
  }

  if (contractsQuery.data.length === 0) {
    return (
      <div className="markets-page">
        <MarketHero trackedCount={0} />
        <div className="page-message">
          No tracked markets are available yet. Start the API in `auto` or `demo` market-source mode to
          seed the terminal with contracts.
        </div>
      </div>
    );
  }

  return (
    <div className="markets-page">
      <MarketHero trackedCount={contractsQuery.data.length} />
      <MarketTape contracts={contractsQuery.data} />
      <MarketOverview contracts={contractsQuery.data} />
      <LiveMarketBrowser />
      <section className="markets-grid">
        {contractsQuery.data.map((contract) => (
          <MarketCard key={contract.ticker} contract={contract} />
        ))}
      </section>
    </div>
  );
}
