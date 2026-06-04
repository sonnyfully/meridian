import type {
  BrowseContractsResponse,
  ContractHistoryResponse,
  CatalystEvent,
  CreatePaperPushSubscriptionRequest,
  CreatePaperAlertRequest,
  CreatePaperReplaySessionRequest,
  Contract,
  KalshiConnectionStatus,
  ModifyPaperOrderRequest,
  OptionChain,
  PaperAlertConfig,
  PaperAlertEventsResponse,
  PaperAlertsResponse,
  PaperBookSnapshot,
  PaperOrderRequest,
  PaperOrderResult,
  PaperOrdersResponse,
  PaperPortfolioResponse,
  PaperPushSubscription,
  PaperPushSubscriptionsResponse,
  PaperReplayOrderRequest,
  PaperReplayOrderResult,
  PaperReplaySession,
  PaperReplaySeekRequest,
  PaperRollRequest,
  PaperRollResult,
  PaperRiskResponse,
  PaperRiskWhatIfRequest,
  PaperRiskWhatIfResponse,
  ProfileMode,
  SimulationSpeedRequest,
  SimulationState,
  UpdatePaperAlertRequest,
  UnderlyingOrderbookSnapshot,
  VolSurfaceSnapshot
} from "@/types/api";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function buildUrl(baseUrl: string, path: string, query?: Record<string, string | undefined>): string {
  const url = new URL(path, baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`);
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined) {
        url.searchParams.set(key, value);
      }
    });
  }
  return url.toString();
}

async function requestJson<T>(
  baseUrl: string,
  path: string,
  init?: RequestInit,
  query?: Record<string, string | undefined>
): Promise<T> {
  const url = buildUrl(baseUrl, path, query);
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {})
      },
      cache: "no-store"
    });
  } catch (error) {
    const message =
      error instanceof Error && error.message
        ? `Unable to reach the Meridian API at ${baseUrl}. Check that the API is running and that CORS allows this frontend origin.`
        : `Unable to reach the Meridian API at ${baseUrl}.`;
    throw new ApiError(message, 0, { cause: error, url });
  }

  if (!response.ok) {
    let detail: unknown;
    try {
      detail = await response.json();
    } catch {
      detail = await response.text();
    }
    const message =
      typeof detail === "object" && detail && "detail" in detail
        ? String(detail.detail)
        : typeof detail === "object" &&
            detail &&
            "order" in detail &&
            typeof detail.order === "object" &&
            detail.order &&
            "status_reason" in detail.order &&
            detail.order.status_reason
          ? String(detail.order.status_reason)
          : response.statusText;
    throw new ApiError(message || "API request failed", response.status, detail);
  }

  return (await response.json()) as T;
}

export function getContracts(baseUrl: string, seriesTicker?: string): Promise<Contract[]> {
  return requestJson<Contract[]>(baseUrl, "/contracts", undefined, {
    series_ticker: seriesTicker
  });
}

export function browseContracts(
  baseUrl: string,
  query?: {
    cursor?: string;
    limit?: number;
    status?: string;
    seriesTicker?: string;
    eventTicker?: string;
    tickers?: string[];
    includeUnsupported?: boolean;
  }
): Promise<BrowseContractsResponse> {
  return requestJson<BrowseContractsResponse>(baseUrl, "/contracts/browse", undefined, {
    cursor: query?.cursor,
    limit: query?.limit ? String(query.limit) : undefined,
    status: query?.status,
    series_ticker: query?.seriesTicker,
    event_ticker: query?.eventTicker,
    tickers: query?.tickers?.join(","),
    include_unsupported: query?.includeUnsupported ? "true" : undefined
  });
}

export function getContract(baseUrl: string, ticker: string): Promise<Contract> {
  return requestJson<Contract>(baseUrl, `/contracts/${ticker}`);
}

export function getContractHistory(
  baseUrl: string,
  ticker: string,
  range: "1h" | "4h" | "1d" | "1w",
  selection?: {
    expiry?: string;
    strike?: number;
    optionType?: "call" | "put";
  }
): Promise<ContractHistoryResponse> {
  return requestJson<ContractHistoryResponse>(baseUrl, `/contracts/${ticker}/history`, undefined, {
    range,
    expiry: selection?.expiry,
    strike: selection?.strike !== undefined ? String(selection.strike) : undefined,
    option_type: selection?.optionType,
  });
}

export function getUnderlyingOrderbook(baseUrl: string, ticker: string): Promise<UnderlyingOrderbookSnapshot> {
  return requestJson<UnderlyingOrderbookSnapshot>(baseUrl, `/contracts/${ticker}/orderbook`);
}

export function getKalshiStatus(baseUrl: string): Promise<KalshiConnectionStatus> {
  return requestJson<KalshiConnectionStatus>(baseUrl, "/contracts/status");
}

export function getOptionChain(baseUrl: string, ticker: string, profile: ProfileMode): Promise<OptionChain> {
  return requestJson<OptionChain>(baseUrl, `/contracts/${ticker}/options`, undefined, {
    profile
  });
}

export function getVolSurface(baseUrl: string, ticker: string, profile: ProfileMode): Promise<VolSurfaceSnapshot> {
  return requestJson<VolSurfaceSnapshot>(baseUrl, `/contracts/${ticker}/vol-surface`, undefined, {
    profile
  });
}

export function getEvents(baseUrl: string, ticker: string): Promise<CatalystEvent[]> {
  return requestJson<CatalystEvent[]>(baseUrl, `/contracts/${ticker}/events`);
}

export function getSimulationState(baseUrl: string): Promise<SimulationState> {
  return requestJson<SimulationState>(baseUrl, "/simulation");
}

export function startSimulation(baseUrl: string): Promise<SimulationState> {
  return requestJson<SimulationState>(baseUrl, "/simulation/start", {
    method: "POST"
  });
}

export function stopSimulation(baseUrl: string): Promise<SimulationState> {
  return requestJson<SimulationState>(baseUrl, "/simulation/stop", {
    method: "POST"
  });
}

export function setSimulationSpeed(baseUrl: string, request: SimulationSpeedRequest): Promise<SimulationState> {
  return requestJson<SimulationState>(baseUrl, "/simulation/speed", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function resetSimulation(baseUrl: string): Promise<SimulationState> {
  return requestJson<SimulationState>(baseUrl, "/simulation/reset", {
    method: "POST"
  });
}

export function getPaperPortfolio(baseUrl: string, accountId: string): Promise<PaperPortfolioResponse> {
  return requestJson<PaperPortfolioResponse>(baseUrl, "/paper/portfolio", {
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function submitPaperOrder(
  baseUrl: string,
  accountId: string,
  order: PaperOrderRequest
): Promise<PaperOrderResult> {
  return requestJson<PaperOrderResult>(baseUrl, "/paper/orders", {
    method: "POST",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(order)
  });
}

export function getPaperOrders(baseUrl: string, accountId: string): Promise<PaperOrdersResponse> {
  return requestJson<PaperOrdersResponse>(baseUrl, "/paper/orders", {
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function submitPaperRoll(
  baseUrl: string,
  accountId: string,
  request: PaperRollRequest
): Promise<PaperRollResult> {
  return requestJson<PaperRollResult>(baseUrl, "/paper/rolls", {
    method: "POST",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(request)
  });
}

export function getPaperRisk(baseUrl: string, accountId: string): Promise<PaperRiskResponse> {
  return requestJson<PaperRiskResponse>(baseUrl, "/paper/risk", {
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function postPaperRiskWhatIf(
  baseUrl: string,
  accountId: string,
  request: PaperRiskWhatIfRequest
): Promise<PaperRiskWhatIfResponse> {
  return requestJson<PaperRiskWhatIfResponse>(baseUrl, "/paper/risk/what-if", {
    method: "POST",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(request)
  });
}

export function getPaperAlerts(baseUrl: string, accountId: string): Promise<PaperAlertsResponse> {
  return requestJson<PaperAlertsResponse>(baseUrl, "/paper/alerts", {
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function createPaperAlert(
  baseUrl: string,
  accountId: string,
  request: CreatePaperAlertRequest
): Promise<PaperAlertConfig> {
  return requestJson<PaperAlertConfig>(baseUrl, "/paper/alerts", {
    method: "POST",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(request)
  });
}

export function updatePaperAlert(
  baseUrl: string,
  accountId: string,
  alertId: string,
  request: UpdatePaperAlertRequest
): Promise<PaperAlertConfig> {
  return requestJson<PaperAlertConfig>(baseUrl, `/paper/alerts/${alertId}`, {
    method: "PATCH",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(request)
  });
}

export function deletePaperAlert(baseUrl: string, accountId: string, alertId: string): Promise<PaperAlertConfig> {
  return requestJson<PaperAlertConfig>(baseUrl, `/paper/alerts/${alertId}`, {
    method: "DELETE",
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function getPaperAlertEvents(baseUrl: string, accountId: string): Promise<PaperAlertEventsResponse> {
  return requestJson<PaperAlertEventsResponse>(baseUrl, "/paper/alerts/events", {
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}

export function getPaperPushSubscriptions(baseUrl: string, accountId: string): Promise<PaperPushSubscriptionsResponse> {
  return requestJson<PaperPushSubscriptionsResponse>(baseUrl, "/paper/alerts/push-subscriptions", {
    headers: {
      "X-Paper-Account-Id": accountId,
    },
  });
}

export function createPaperPushSubscription(
  baseUrl: string,
  accountId: string,
  request: CreatePaperPushSubscriptionRequest
): Promise<PaperPushSubscription> {
  return requestJson<PaperPushSubscription>(baseUrl, "/paper/alerts/push-subscriptions", {
    method: "POST",
    headers: {
      "X-Paper-Account-Id": accountId,
    },
    body: JSON.stringify(request),
  });
}

export function deletePaperPushSubscription(
  baseUrl: string,
  accountId: string,
  subscriptionId: string
): Promise<PaperPushSubscription> {
  return requestJson<PaperPushSubscription>(baseUrl, `/paper/alerts/push-subscriptions/${subscriptionId}`, {
    method: "DELETE",
    headers: {
      "X-Paper-Account-Id": accountId,
    },
  });
}

export function createPaperReplaySession(
  baseUrl: string,
  request: CreatePaperReplaySessionRequest
): Promise<PaperReplaySession> {
  return requestJson<PaperReplaySession>(baseUrl, "/paper/replay/sessions", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function getPaperReplaySession(baseUrl: string, sessionId: string): Promise<PaperReplaySession> {
  return requestJson<PaperReplaySession>(baseUrl, `/paper/replay/sessions/${sessionId}`);
}

export function seekPaperReplaySession(
  baseUrl: string,
  sessionId: string,
  request: PaperReplaySeekRequest
): Promise<PaperReplaySession> {
  return requestJson<PaperReplaySession>(baseUrl, `/paper/replay/sessions/${sessionId}/seek`, {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function submitPaperReplayOrder(
  baseUrl: string,
  sessionId: string,
  request: PaperReplayOrderRequest
): Promise<PaperReplayOrderResult> {
  return requestJson<PaperReplayOrderResult>(baseUrl, `/paper/replay/sessions/${sessionId}/orders`, {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function deletePaperReplaySession(baseUrl: string, sessionId: string): Promise<{ status: string }> {
  return requestJson<{ status: string }>(baseUrl, `/paper/replay/sessions/${sessionId}`, {
    method: "DELETE",
  });
}

export function getPaperBook(
  baseUrl: string,
  ticker: string,
  expiry: string,
  strike: number,
  optionType: "call" | "put"
): Promise<PaperBookSnapshot> {
  return requestJson<PaperBookSnapshot>(
    baseUrl,
    `/paper/book/${ticker}/${encodeURIComponent(expiry)}/${strike}/${optionType}`
  );
}

export function modifyPaperOrder(
  baseUrl: string,
  accountId: string,
  orderId: string,
  request: ModifyPaperOrderRequest
): Promise<PaperOrderResult> {
  return requestJson<PaperOrderResult>(baseUrl, `/paper/orders/${orderId}`, {
    method: "PATCH",
    headers: {
      "X-Paper-Account-Id": accountId
    },
    body: JSON.stringify(request)
  });
}

export function cancelPaperOrder(baseUrl: string, accountId: string, orderId: string): Promise<PaperOrderResult> {
  return requestJson<PaperOrderResult>(baseUrl, `/paper/orders/${orderId}`, {
    method: "DELETE",
    headers: {
      "X-Paper-Account-Id": accountId
    }
  });
}
