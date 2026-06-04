import type { OptionChain, OptionSelection, PaperPosition, PricingResult } from "@/types/api";

export function findPricing(
  chain: OptionChain,
  selection: OptionSelection | null
): PricingResult | null {
  if (!selection) {
    return null;
  }
  const rows = selection.optionType === "call" ? chain.calls : chain.puts;
  const expiryIndex = chain.expiries.indexOf(selection.expiry);
  const strikeIndex = chain.strikes.findIndex((strike) => strike === selection.strike);
  if (expiryIndex < 0 || strikeIndex < 0) {
    return null;
  }
  return rows[expiryIndex]?.[strikeIndex] ?? null;
}

export function defaultSelection(chain: OptionChain, preferredType: "call" | "put" = "call"): OptionSelection {
  const targetStrike = chain.strikes.reduce((best, current) => {
    const currentDistance = Math.abs(current - chain.underlying.current_price);
    const bestDistance = Math.abs(best - chain.underlying.current_price);
    return currentDistance < bestDistance ? current : best;
  }, chain.strikes[0] ?? 0.5);

  return {
    expiry: chain.expiries[0] ?? "",
    strike: targetStrike,
    optionType: preferredType
  };
}

export function selectionFromPosition(position: PaperPosition): OptionSelection {
  return {
    expiry: position.option.expiry,
    strike: position.option.strike,
    optionType: position.option.option_type
  };
}

export function buildSelectionQuery(selection: OptionSelection): URLSearchParams {
  const params = new URLSearchParams();
  params.set("expiry", selection.expiry);
  params.set("strike", String(selection.strike));
  params.set("optionType", selection.optionType);
  return params;
}

export function parseSelection(searchParams: URLSearchParams): OptionSelection | null {
  const expiry = searchParams.get("expiry");
  const strike = searchParams.get("strike");
  const optionType = searchParams.get("optionType");
  if (!expiry || !strike || (optionType !== "call" && optionType !== "put")) {
    return null;
  }
  return {
    expiry,
    strike: Number(strike),
    optionType
  };
}
