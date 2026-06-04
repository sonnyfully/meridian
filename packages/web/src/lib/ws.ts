import type {
  PaperAlertEventStreamMessage,
  PaperBookStreamMessage,
  PaperEventStreamMessage,
  PriceStreamMessage,
  ProfileMode
} from "@/types/api";

function toWebSocketUrl(baseUrl: string): string {
  const url = new URL(baseUrl);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

export function createPriceStreamUrl(baseUrl: string, ticker: string, profile: ProfileMode): string {
  const root = toWebSocketUrl(baseUrl);
  const url = new URL("/ws/price-stream", root.endsWith("/") ? root : `${root}/`);
  url.searchParams.set("ticker", ticker);
  url.searchParams.set("profile", profile);
  return url.toString();
}

export function parsePriceStreamMessage(raw: string): PriceStreamMessage {
  return JSON.parse(raw) as PriceStreamMessage;
}

export function createPaperEventsUrl(baseUrl: string, accountId: string): string {
  const root = toWebSocketUrl(baseUrl);
  const url = new URL("/ws/paper-events", root.endsWith("/") ? root : `${root}/`);
  url.searchParams.set("account_id", accountId);
  return url.toString();
}

export function parsePaperEventMessage(raw: string): PaperEventStreamMessage {
  return JSON.parse(raw) as PaperEventStreamMessage;
}

export function createAlertsUrl(baseUrl: string, accountId: string): string {
  const root = toWebSocketUrl(baseUrl);
  const url = new URL("/ws/alerts", root.endsWith("/") ? root : `${root}/`);
  url.searchParams.set("account_id", accountId);
  return url.toString();
}

export function parseAlertEventMessage(raw: string): PaperAlertEventStreamMessage {
  return JSON.parse(raw) as PaperAlertEventStreamMessage;
}

export function createPaperBookUrl(
  baseUrl: string,
  ticker: string,
  expiry: string,
  strike: number,
  optionType: "call" | "put"
): string {
  const root = toWebSocketUrl(baseUrl);
  const url = new URL("/ws/paper-book", root.endsWith("/") ? root : `${root}/`);
  url.searchParams.set("ticker", ticker);
  url.searchParams.set("expiry", expiry);
  url.searchParams.set("strike", String(strike));
  url.searchParams.set("option_type", optionType);
  return url.toString();
}

export function parsePaperBookMessage(raw: string): PaperBookStreamMessage {
  return JSON.parse(raw) as PaperBookStreamMessage;
}
