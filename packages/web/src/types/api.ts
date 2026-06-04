export type ProfileMode = "trading" | "dashboard";
export type DensityMode = "comfortable" | "compact";
export type ThemeMode = "light" | "dark";
export type PriceDisplayMode = "probability" | "cents";
export type CallPutEmphasis = "balanced" | "calls" | "puts";
export type LiveStatus = "live" | "reconnecting" | "stale" | "offline";
export type SimulationSpeedMultiplier = 1 | 2 | 5 | 10;
export type PaperOrderType = "market" | "limit";
export type PaperTimeInForce = "gtc" | "gtd";
export type PaperMatchingMode = "continuous" | "batch";
export type PaperLiquidityRole = "maker" | "taker" | "backstop";
export type PaperRollLeg = "close" | "open";
export type PaperRollMode = "simple" | "strategy";
export type PaperRollStatus = "completed" | "partial" | "rejected";
export type PaperReplayOrderStatus = "working" | "filled" | "canceled" | "rejected";
export type PaperOrderStatus =
  | "submitted"
  | "accepted"
  | "working"
  | "partially_filled"
  | "filled"
  | "canceled"
  | "rejected"
  | "expired";

export interface UnderlyingContract {
  ticker: string;
  series_ticker: string;
  title: string;
  current_price: number;
  bid: number;
  ask: number;
  volume_24h: number;
  open_interest: number;
  resolution_date: string;
  status: "open" | "closed" | "settled";
  category: string;
  market_family?: "binary" | "range_bucket" | "partition_bucket";
  family_id?: string | null;
}

export interface Contract extends UnderlyingContract {
  terminal_supported: boolean;
  terminal_reason: string | null;
}

export interface BrowseContractsResponse {
  markets: Contract[];
  cursor: string | null;
}

export interface UnderlyingOrderbookLevel {
  price: number;
  quantity: number;
}

export interface UnderlyingOrderbookSnapshot {
  ticker: string;
  yes_bids: UnderlyingOrderbookLevel[];
  no_bids: UnderlyingOrderbookLevel[];
  best_yes_bid: number | null;
  best_yes_ask: number | null;
  best_no_bid: number | null;
  best_no_ask: number | null;
  updated_at: string;
  source: string;
}

export interface KalshiConnectionStatus {
  enabled: boolean;
  auth_configured: boolean;
  rest_base_url: string;
  websocket_url: string | null;
  websocket_connected: boolean;
  subscribed_tickers: string[];
  subscribed_orderbook_tickers: string[];
  last_message_at: string | null;
  last_error: string | null;
}

export interface Option {
  underlying: UnderlyingContract;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  lifecycle_phase: "early" | "catalyst" | "terminal";
}

export interface GreeksResultModel {
  delta: number;
  gamma: number;
  vega: number;
  theta: number;
  rho: number;
  theta_inverted: boolean;
}

export interface PricingResult {
  option: Option;
  price: number;
  bid: number;
  ask: number;
  greeks: GreeksResultModel;
  model_used: "logit_normal" | "jump_diffusion" | "terminal_mixture" | "range_bucket";
  reference_price: number | null;
  reference_model_used: "logit_normal" | "jump_diffusion" | "terminal_mixture" | "range_bucket" | null;
  reference_price_std_error: number | null;
  cumulative_variance: number;
  implied_vol: number;
  pricing_timestamp: string;
  validation_passed: boolean;
}

export interface CatalystEvent {
  name: string;
  event_time: string;
  category: string;
  expected_vol_impact: number;
  kernel_bandwidth: number;
  status: "upcoming" | "fired";
  fired_at: string | null;
}

export interface VolSurfaceSnapshot {
  underlying_price: number;
  strikes: number[];
  taus: number[];
  base_sigma_x: number;
  implied_vols: number[][];
  cumulative_variances: number[][];
  butterfly_ok: boolean;
  calendar_ok: boolean;
}

export interface OptionChain {
  underlying: UnderlyingContract;
  expiries: string[];
  strikes: number[];
  calls: PricingResult[][];
  puts: PricingResult[][];
  vol_surface: VolSurfaceSnapshot;
  events_in_range: CatalystEvent[];
  generated_at: string;
}

export interface PaperPosition {
  option: Option;
  quantity: number;
  avg_entry_price: number;
  side: "long" | "short";
  opened_at: string;
  mark_price: number | null;
  last_marked_at: string | null;
  attribution: PaperPositionAttribution;
}

export interface PaperPositionAttribution {
  delta_pnl: number;
  theta_pnl: number;
  vega_pnl: number;
  residual_pnl: number;
  attributed_through: string | null;
  baseline_underlying_mid: number | null;
  baseline_mark_price: number | null;
  baseline_implied_vol: number | null;
  baseline_delta: number | null;
  baseline_theta: number | null;
  baseline_vega: number | null;
  baseline_timestamp: string | null;
}

export interface PaperFill {
  option: Option;
  side: "buy" | "sell";
  quantity: number;
  fill_price: number;
  filled_at: string;
  roll_id: string | null;
  roll_leg: PaperRollLeg | null;
}

export interface PaperPortfolio {
  positions: PaperPosition[];
  fills: PaperFill[];
  cash: number;
  reserved_margin: number;
  realized_pnl: number;
  unrealized_pnl: number;
  aggregate_delta: number;
  aggregate_gamma: number;
  aggregate_vega: number;
  aggregate_theta: number;
  concentration_by_contract: Record<string, number>;
  concentration_by_category: Record<string, number>;
  warnings: string[];
  last_updated: string;
}

export interface PaperPortfolioResponse {
  account_id: string;
  portfolio: PaperPortfolio;
  day_start_equity: number;
  daily_pnl: number;
  reserved_order_cash: number;
  reserved_order_margin: number;
  available_to_trade: number;
}

export interface RiskIssue {
  check: string;
  severity: string;
  message: string;
  context: Record<string, string | number>;
}

export interface RiskCheckReport {
  passed: boolean;
  issues: RiskIssue[];
}

export interface CircuitBreakerState {
  level: string | null;
  halt_trading: boolean;
  halt_minutes: number;
  widen_spreads: boolean;
  halt_quoting: boolean;
  messages: string[];
}

export interface PortfolioTransitionResult {
  portfolio: PaperPortfolio;
  pre_trade_checks: RiskCheckReport;
  post_trade_checks: RiskCheckReport;
  circuit_breaker_state: CircuitBreakerState;
  fill_applied: boolean;
  warnings: string[];
}

export interface PaperOrderRequest {
  underlying_ticker: string;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  side: "buy" | "sell";
  quantity: number;
  profile: ProfileMode;
  order_type: PaperOrderType;
  limit_price: number | null;
  time_in_force: PaperTimeInForce;
  expires_at: string | null;
}

export interface ModifyPaperOrderRequest {
  limit_price?: number | null;
  quantity?: number;
  time_in_force?: PaperTimeInForce;
  expires_at?: string | null;
}

export interface PaperOrder {
  order_id: string;
  account_id: string;
  underlying_ticker: string;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  side: "buy" | "sell";
  order_type: PaperOrderType;
  time_in_force: PaperTimeInForce;
  limit_price: number | null;
  expires_at: string | null;
  quantity: number;
  filled_quantity: number;
  remaining_quantity: number;
  status: PaperOrderStatus;
  status_reason: string | null;
  roll_id: string | null;
  roll_leg: PaperRollLeg | null;
  created_at: string;
  updated_at: string;
}

export interface PaperOrderResult extends PortfolioTransitionResult {
  order: PaperOrder;
}

export interface PaperRollContractLeg {
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  quantity: number;
}

export interface PaperSimpleRollRequest {
  mode?: "simple";
  underlying_ticker: string;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  target_expiry: string;
  quantity: number;
  profile: ProfileMode;
  order_type: "market";
}

export interface PaperStrategyRollRequest {
  mode: "strategy";
  underlying_ticker: string;
  profile: ProfileMode;
  order_type: "market";
  close_legs: PaperRollContractLeg[];
  open_legs: PaperRollContractLeg[];
}

export type PaperRollRequest = PaperSimpleRollRequest | PaperStrategyRollRequest;

export interface PaperRollExecutionLeg {
  phase: PaperRollLeg;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  quantity: number;
  result: PaperOrderResult | null;
  message: string | null;
}

export interface PaperRollResult {
  roll_id: string;
  status: PaperRollStatus;
  close_result: PaperOrderResult | null;
  open_result: PaperOrderResult | null;
  leg_results: PaperRollExecutionLeg[];
  message: string | null;
}

export interface PaperOrdersResponse {
  working_orders: PaperOrder[];
  recent_orders: PaperOrder[];
  reserved_order_cash: number;
  reserved_order_margin: number;
  available_to_trade: number;
}

export interface RiskLimitUsage {
  key: string;
  label: string;
  current: number;
  limit: number;
  utilization: number;
  breached: boolean;
}

export interface ConcentrationSlice {
  label: string;
  value: number;
  limit: number;
  breached: boolean;
}

export interface RiskScenarioResult {
  key: string;
  label: string;
  description: string;
  pnl: number;
  equity: number;
}

export interface PaperRiskResponse {
  account_id: string;
  equity: number;
  cash: number;
  reserved_margin: number;
  reserved_order_cash: number;
  reserved_order_margin: number;
  available_to_trade: number;
  capital_committed: number;
  capital_utilization: number;
  aggregate_delta: number;
  aggregate_gamma: number;
  aggregate_vega: number;
  aggregate_theta: number;
  limit_usage: RiskLimitUsage[];
  concentration_by_contract: ConcentrationSlice[];
  concentration_by_category: ConcentrationSlice[];
  scenarios: RiskScenarioResult[];
  warnings: string[];
  updated_at: string;
}

export interface PaperRiskWhatIfRequest {
  ticker: string;
  shocked_mid: number;
}

export interface RiskDeltaSummary {
  equity: number;
  unrealized_pnl: number;
  aggregate_delta: number;
  aggregate_gamma: number;
  aggregate_vega: number;
  aggregate_theta: number;
  capital_utilization: number;
  breached_limit_keys: string[];
}

export interface PaperRiskWhatIfResponse {
  baseline: PaperRiskResponse;
  projected: PaperRiskResponse;
  changes: RiskDeltaSummary;
}

export type PaperAlertType = "price_cross" | "risk_utilization" | "catalyst_approaching";
export type PaperAlertSeverity = "info" | "warning" | "critical";

export interface PaperAlertConfig {
  id: string;
  enabled: boolean;
  type: PaperAlertType;
  ticker: string | null;
  settings: Record<string, string | number | boolean | null>;
  cooldown_seconds: number;
  created_at: string;
  updated_at: string;
}

export interface CreatePaperAlertRequest {
  enabled: boolean;
  type: PaperAlertType;
  ticker: string | null;
  settings: Record<string, string | number | boolean | null>;
  cooldown_seconds: number;
}

export interface UpdatePaperAlertRequest {
  enabled?: boolean;
  type?: PaperAlertType;
  ticker?: string | null;
  settings?: Record<string, string | number | boolean | null>;
  cooldown_seconds?: number;
}

export interface PaperAlertsResponse {
  alerts: PaperAlertConfig[];
}

export interface PaperAlertEvent {
  event_id: string;
  alert_id: string;
  triggered_at: string;
  title: string;
  message: string;
  severity: PaperAlertSeverity;
  read: boolean;
}

export interface PaperAlertEventsResponse {
  events: PaperAlertEvent[];
}

export interface PaperPushSubscription {
  subscription_id: string;
  account_id: string;
  endpoint: string;
  key_p256dh: string;
  key_auth: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
  last_error: string | null;
}

export interface CreatePaperPushSubscriptionRequest {
  endpoint: string;
  key_p256dh: string;
  key_auth: string;
  enabled: boolean;
}

export interface PaperPushSubscriptionsResponse {
  subscriptions: PaperPushSubscription[];
}

export interface HistoryPoint {
  timestamp: string;
  value: number;
}

export interface CatalystMarker {
  name: string;
  event_time: string;
  status: string;
}

export interface SelectedOptionHistory {
  option: Option;
  mark: HistoryPoint[];
  bid: HistoryPoint[];
  ask: HistoryPoint[];
  mid: HistoryPoint[];
  implied_vol: HistoryPoint[];
  delta: HistoryPoint[];
  gamma: HistoryPoint[];
  vega: HistoryPoint[];
  theta: HistoryPoint[];
}

export interface ContractHistoryResponse {
  ticker: string;
  range: "1h" | "4h" | "1d" | "1w";
  underlying: HistoryPoint[];
  atm_iv: HistoryPoint[];
  catalysts: CatalystMarker[];
  selected_option: SelectedOptionHistory | null;
}

export interface CreatePaperReplaySessionRequest {
  ticker: string;
  range: "1h" | "4h" | "1d" | "1w";
  initial_cash?: number | null;
}

export interface PaperReplayOrder {
  order_id: string;
  session_id: string;
  ticker: string;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  side: "buy" | "sell";
  quantity: number;
  filled_quantity: number;
  remaining_quantity: number;
  order_type: PaperOrderType;
  limit_price: number | null;
  status: PaperReplayOrderStatus;
  created_at: string;
  updated_at: string;
  status_reason: string | null;
}

export interface PaperReplaySession {
  session_id: string;
  ticker: string;
  range: "1h" | "4h" | "1d" | "1w";
  window_start: string;
  window_end: string;
  cursor_time: string;
  portfolio: PaperPortfolio;
  working_orders: PaperReplayOrder[];
  recent_orders: PaperReplayOrder[];
  created_at: string;
  updated_at: string;
}

export interface PaperReplayOrderRequest {
  ticker: string;
  option_type: "call" | "put";
  strike: number;
  expiry: string;
  side: "buy" | "sell";
  quantity: number;
  order_type: PaperOrderType;
  limit_price: number | null;
}

export interface PaperReplaySeekRequest {
  cursor_time: string;
}

export interface PaperReplayOrderResult {
  session: PaperReplaySession;
  order: PaperReplayOrder;
  fill: PaperFill | null;
  message: string | null;
}

export interface PaperBookLevel {
  price: number;
  quantity: number;
  order_count: number;
}

export interface PaperBookSnapshot {
  underlying_ticker: string;
  expiry: string;
  strike: number;
  option_type: "call" | "put";
  mode: PaperMatchingMode;
  bids: PaperBookLevel[];
  asks: PaperBookLevel[];
  model_bid: number;
  model_ask: number;
  model_price: number;
  updated_at: string;
  next_auction_at: string | null;
  indicative_clearing_price: number | null;
  indicative_matched_quantity: number | null;
}

export interface PriceStreamSnapshotMessage {
  type: "snapshot";
  ticker: string;
  profile: ProfileMode;
  chain: OptionChain;
}

export interface PriceStreamErrorMessage {
  type: "error";
  ticker: string;
  profile?: ProfileMode;
  message: string;
}

export type PriceStreamMessage = PriceStreamSnapshotMessage | PriceStreamErrorMessage;

export interface PaperEventConnectedMessage {
  type: "connected";
  account_id: string;
}

export interface PaperEventErrorMessage {
  type: "error";
  message: string;
}

export interface PaperEventMessage {
  type:
    | "order_accepted"
    | "order_working"
    | "order_modified"
    | "order_filled"
    | "order_canceled"
    | "order_rejected"
    | "order_expired";
  account_id: string;
  order: PaperOrder;
  fill: PaperFill | null;
  message: string | null;
  liquidity_role: PaperLiquidityRole | null;
}

export type PaperEventStreamMessage =
  | PaperEventConnectedMessage
  | PaperEventErrorMessage
  | PaperEventMessage;

export interface PaperBookStreamSnapshotMessage {
  type: "snapshot";
  book: PaperBookSnapshot;
}

export interface PaperBookStreamErrorMessage {
  type: "error";
  message: string;
}

export type PaperBookStreamMessage = PaperBookStreamSnapshotMessage | PaperBookStreamErrorMessage;

export interface AlertEventConnectedMessage {
  type: "connected";
  account_id: string;
}

export interface AlertEventErrorMessage {
  type: "error";
  message: string;
}

export interface AlertEventStreamMessage {
  type: "event";
  event: PaperAlertEvent;
}

export type PaperAlertEventStreamMessage =
  | AlertEventConnectedMessage
  | AlertEventErrorMessage
  | AlertEventStreamMessage;

export interface SimulationState {
  enabled: boolean;
  running: boolean;
  speed_multiplier: SimulationSpeedMultiplier;
  base_tick_interval_seconds: number;
  effective_tick_interval_seconds: number;
  market_source_mode: "auto" | "live" | "demo";
}

export interface SimulationSpeedRequest {
  speed_multiplier: SimulationSpeedMultiplier;
}

export interface OptionSelection {
  expiry: string;
  strike: number;
  optionType: "call" | "put";
}

export interface AppSettings {
  apiBaseUrl: string;
  paperAccountId: string;
  density: DensityMode;
  theme: ThemeMode;
  lastProfile: ProfileMode;
  browserNotificationsEnabled: boolean;
  backgroundPushEnabled: boolean;
  backgroundPushSubscriptionId: string | null;
}
