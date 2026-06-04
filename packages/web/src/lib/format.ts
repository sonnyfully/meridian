const DATE_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit"
});

export function formatProbability(value: number, mode: "probability" | "cents" = "probability"): string {
  const clamped = Math.max(0, Math.min(1, value));
  const scaled = clamped * 100;
  if (mode === "cents") {
    return `${scaled.toFixed(0)}c`;
  }
  return `${scaled.toFixed(1)}%`;
}

export function formatSigned(value: number, digits = 2): string {
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(digits)}`;
}

export function formatCurrencyLike(value: number): string {
  return `${(value * 100).toFixed(1)}c`;
}

export function formatCompactNumber(value: number): string {
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1
  }).format(value);
}

export function formatDateTime(value: string): string {
  return DATE_FORMATTER.format(new Date(value));
}

export function formatDateShort(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric"
  }).format(new Date(value));
}

export function formatPercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export function formatMarketTicker(ticker: string): string {
  return ticker.replace(/^KX/i, "");
}
