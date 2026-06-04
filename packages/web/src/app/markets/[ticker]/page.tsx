import { TradingTerminal } from "@/components/terminal/trading-terminal";

export default async function MarketTerminalPage({
  params
}: {
  params: Promise<{ ticker: string }>;
}) {
  const { ticker } = await params;
  return <TradingTerminal ticker={ticker} />;
}
