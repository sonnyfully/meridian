"use client";

import { useEffect, useState } from "react";

import {
  useCreatePaperAlert,
  useDeletePaperAlert,
  usePaperAlerts,
  useUpdatePaperAlert,
} from "@/hooks/usePaperAlerts";
import { useCreatePushSubscription, useDeletePushSubscription, usePushSubscriptions } from "@/hooks/usePushSubscriptions";
import { buildLocalPushSubscription, ensureAlertWorker } from "@/lib/alert-worker";
import type { CreatePaperAlertRequest, PaperAlertConfig, PaperAlertType } from "@/types/api";
import { formatDateTime } from "@/lib/format";
import { useAlertCenter } from "@/providers/alert-center-provider";
import { useSettings } from "@/providers/settings-provider";
import { Badge, Button, Input, Panel, Select } from "@/components/ui/primitives";

const RISK_LIMIT_OPTIONS = [
  { value: "portfolio_delta", label: "Portfolio delta" },
  { value: "portfolio_gamma_per_cent", label: "Portfolio gamma per cent" },
  { value: "portfolio_vega_per_pct", label: "Portfolio vega per pct" },
  { value: "single_contract_concentration", label: "Single contract concentration" },
  { value: "single_category_concentration", label: "Single category concentration" },
];

function alertSummary(alert: PaperAlertConfig): string {
  if (alert.type === "price_cross") {
    return `${alert.ticker} ${alert.settings.direction} ${alert.settings.target_price}`;
  }
  if (alert.type === "risk_utilization") {
    return `${String(alert.settings.limit_key)} at ${Number(alert.settings.threshold).toFixed(2)}`;
  }
  return `${alert.ticker} within ${alert.settings.lead_minutes} minutes`;
}

function AlertRow({ alert }: { alert: PaperAlertConfig }) {
  const updateMutation = useUpdatePaperAlert();
  const deleteMutation = useDeletePaperAlert();
  const [cooldownSeconds, setCooldownSeconds] = useState(String(alert.cooldown_seconds));
  const parsedCooldownSeconds = Number(cooldownSeconds);
  const hasValidCooldownSeconds = Number.isFinite(parsedCooldownSeconds) && parsedCooldownSeconds >= 0;

  return (
    <div className="list-table__row list-table__row--static settings-alert-row">
      <div>
        <div className="list-table__title">{alert.type.replaceAll("_", " ")}</div>
        <div className="list-table__meta">{alertSummary(alert)}</div>
      </div>
      <div className="settings-alert-row__controls">
        <Input value={cooldownSeconds} onChange={(event) => setCooldownSeconds(event.target.value)} />
        <Button
          variant="secondary"
          onClick={() =>
            void updateMutation.mutateAsync({
              alertId: alert.id,
              request: { cooldown_seconds: parsedCooldownSeconds || 0 },
            })
          }
          disabled={!hasValidCooldownSeconds}
        >
          Save
        </Button>
        <Button
          variant={alert.enabled ? "ghost" : "secondary"}
          onClick={() =>
            void updateMutation.mutateAsync({
              alertId: alert.id,
              request: { enabled: !alert.enabled },
            })
          }
        >
          {alert.enabled ? "Disable" : "Enable"}
        </Button>
        <Button variant="ghost" onClick={() => void deleteMutation.mutateAsync(alert.id)}>
          Delete
        </Button>
      </div>
    </div>
  );
}

export function AlertsSettingsPanel() {
  const alertsQuery = usePaperAlerts();
  const pushSubscriptionsQuery = usePushSubscriptions();
  const createMutation = useCreatePaperAlert();
  const createPushSubscriptionMutation = useCreatePushSubscription();
  const deletePushSubscriptionMutation = useDeletePushSubscription();
  const { events } = useAlertCenter();
  const { settings, updateSettings } = useSettings();
  const [type, setType] = useState<PaperAlertType>("price_cross");
  const [ticker, setTicker] = useState("KXFEDDECISION-26MAY06");
  const [direction, setDirection] = useState<"above" | "below">("above");
  const [targetPrice, setTargetPrice] = useState("0.55");
  const [limitKey, setLimitKey] = useState("portfolio_delta");
  const [threshold, setThreshold] = useState("0.80");
  const [leadMinutes, setLeadMinutes] = useState("15");
  const [cooldownSeconds, setCooldownSeconds] = useState("300");
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">("unsupported");
  const parsedTargetPrice = Number(targetPrice);
  const parsedThreshold = Number(threshold);
  const parsedLeadMinutes = Number(leadMinutes);
  const parsedCooldownSeconds = Number(cooldownSeconds);
  const hasTicker = ticker.trim().length > 0;
  const hasValidTargetPrice = Number.isFinite(parsedTargetPrice) && parsedTargetPrice >= 0 && parsedTargetPrice <= 1;
  const hasValidThreshold = Number.isFinite(parsedThreshold) && parsedThreshold >= 0 && parsedThreshold <= 1;
  const hasValidLeadMinutes = Number.isFinite(parsedLeadMinutes) && parsedLeadMinutes >= 1;
  const hasValidCooldownSeconds = Number.isFinite(parsedCooldownSeconds) && parsedCooldownSeconds >= 0;
  const canCreateAlert =
    hasValidCooldownSeconds &&
    ((type === "price_cross" && hasTicker && hasValidTargetPrice) ||
      (type === "risk_utilization" && hasValidThreshold) ||
      (type === "catalyst_approaching" && hasTicker && hasValidLeadMinutes));

  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      setPermission("unsupported");
      return;
    }
    setPermission(Notification.permission);
  }, []);

  function buildCreateRequest(): CreatePaperAlertRequest {
    if (type === "price_cross") {
      return {
        enabled: true,
        type,
        ticker,
        settings: {
          direction,
          target_price: Number(targetPrice),
        },
        cooldown_seconds: Number(cooldownSeconds) || 0,
      };
    }
    if (type === "risk_utilization") {
      return {
        enabled: true,
        type,
        ticker: null,
        settings: {
          limit_key: limitKey,
          threshold: Number(threshold),
        },
        cooldown_seconds: Number(cooldownSeconds) || 0,
      };
    }
    return {
      enabled: true,
      type,
      ticker,
      settings: {
        lead_minutes: Number(leadMinutes) || 1,
      },
      cooldown_seconds: Number(cooldownSeconds) || 0,
    };
  }

  async function requestBrowserPermission() {
    if (typeof window === "undefined" || !("Notification" in window)) {
      setPermission("unsupported");
      return;
    }
    const next = await Notification.requestPermission();
    setPermission(next);
    if (next === "granted") {
      updateSettings({ browserNotificationsEnabled: true });
    }
  }

  async function enableBackgroundPush() {
    const registration = await ensureAlertWorker();
    if (registration === null) {
      return;
    }
    const created = await createPushSubscriptionMutation.mutateAsync(buildLocalPushSubscription());
    updateSettings({
      backgroundPushEnabled: true,
      backgroundPushSubscriptionId: created.subscription_id,
    });
  }

  async function disableBackgroundPush() {
    const subscriptionId =
      settings.backgroundPushSubscriptionId ?? pushSubscriptionsQuery.data?.subscriptions[0]?.subscription_id ?? null;
    if (subscriptionId) {
      await deletePushSubscriptionMutation.mutateAsync(subscriptionId);
    }
    updateSettings({
      backgroundPushEnabled: false,
      backgroundPushSubscriptionId: null,
    });
  }

  return (
    <Panel title="Alerts" eyebrow="Operator Inbox">
      <div className="settings-form">
        <div className="settings-form__field">
          <span>Browser notifications</span>
          <span className="settings-form__hint">
            Optional desktop notifications mirror the existing in-app alert stream while the app is open.
          </span>
          <div className="settings-form__actions">
            <Badge tone={permission === "granted" ? "accent" : permission === "denied" ? "warning" : "default"}>
              Permission {permission}
            </Badge>
            <Button variant="secondary" onClick={() => void requestBrowserPermission()} disabled={permission === "granted"}>
              Request permission
            </Button>
            <Button
              variant={settings.browserNotificationsEnabled ? "primary" : "ghost"}
              onClick={() =>
                updateSettings({
                  browserNotificationsEnabled: settings.browserNotificationsEnabled ? false : permission === "granted",
                })
              }
              disabled={permission !== "granted"}
            >
              {settings.browserNotificationsEnabled ? "Disable desktop alerts" : "Enable desktop alerts"}
            </Button>
          </div>
        </div>

        <div className="settings-form__field">
          <span>Background alert delivery</span>
          <span className="settings-form__hint">
            Service-worker notifications are tracked separately from foreground desktop alerts.
          </span>
          <div className="settings-form__actions">
            <Badge tone={settings.backgroundPushEnabled ? "accent" : "default"}>
              {settings.backgroundPushEnabled ? "Active" : "Inactive"}
            </Badge>
            <Badge tone="default">
              {pushSubscriptionsQuery.data?.subscriptions.length ?? 0} subscription
              {(pushSubscriptionsQuery.data?.subscriptions.length ?? 0) === 1 ? "" : "s"}
            </Badge>
            <Button
              variant={settings.backgroundPushEnabled ? "ghost" : "secondary"}
              onClick={() => void (settings.backgroundPushEnabled ? disableBackgroundPush() : enableBackgroundPush())}
              disabled={createPushSubscriptionMutation.isPending || deletePushSubscriptionMutation.isPending}
            >
              {settings.backgroundPushEnabled ? "Disable worker alerts" : "Enable worker alerts"}
            </Button>
          </div>
          {pushSubscriptionsQuery.data?.subscriptions[0]?.last_error ? (
            <div className="ticket__error">{pushSubscriptionsQuery.data.subscriptions[0].last_error}</div>
          ) : null}
        </div>

        <label className="settings-form__field">
          <span>Alert type</span>
          <Select value={type} onChange={(event) => setType(event.target.value as PaperAlertType)}>
            <option value="price_cross">Price cross</option>
            <option value="risk_utilization">Risk utilization</option>
            <option value="catalyst_approaching">Catalyst approaching</option>
          </Select>
        </label>

        {type === "price_cross" || type === "catalyst_approaching" ? (
          <label className="settings-form__field">
            <span>Ticker</span>
            <Input value={ticker} onChange={(event) => setTicker(event.target.value)} />
          </label>
        ) : null}

        {type === "price_cross" ? (
          <>
            <label className="settings-form__field">
              <span>Direction</span>
              <Select value={direction} onChange={(event) => setDirection(event.target.value as "above" | "below")}>
                <option value="above">Above</option>
                <option value="below">Below</option>
              </Select>
            </label>
            <label className="settings-form__field">
              <span>Target price</span>
              <Input value={targetPrice} onChange={(event) => setTargetPrice(event.target.value)} />
            </label>
          </>
        ) : null}

        {type === "risk_utilization" ? (
          <>
            <label className="settings-form__field">
              <span>Limit</span>
              <Select value={limitKey} onChange={(event) => setLimitKey(event.target.value)}>
                {RISK_LIMIT_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </label>
            <label className="settings-form__field">
              <span>Threshold</span>
              <Input value={threshold} onChange={(event) => setThreshold(event.target.value)} />
            </label>
          </>
        ) : null}

        {type === "catalyst_approaching" ? (
          <label className="settings-form__field">
            <span>Lead minutes</span>
            <Input value={leadMinutes} onChange={(event) => setLeadMinutes(event.target.value)} />
          </label>
        ) : null}

        <label className="settings-form__field">
          <span>Cooldown seconds</span>
          <Input value={cooldownSeconds} onChange={(event) => setCooldownSeconds(event.target.value)} />
        </label>

        <div className="settings-form__actions">
          <Button onClick={() => void createMutation.mutateAsync(buildCreateRequest())} disabled={!canCreateAlert}>
            Create alert
          </Button>
        </div>

        {alertsQuery.isLoading ? <div className="page-message">Loading alert rules...</div> : null}
        {alertsQuery.isError ? <div className="ticket__error">Unable to load alert rules.</div> : null}

        <div className="list-table">
          {alertsQuery.data?.alerts.length ? null : <div className="empty-state">No alert rules yet.</div>}
          {alertsQuery.data?.alerts.map((alert) => (
            <AlertRow key={alert.id} alert={alert} />
          ))}
        </div>

        <Panel title="Recent Alert Events" eyebrow="History">
          <div className="list-table">
            {events.length ? null : <div className="empty-state">No alert events yet.</div>}
            {events.map((event) => (
              <div key={event.event_id} className="list-table__row list-table__row--static">
                <div>
                  <div className="list-table__title">{event.title}</div>
                  <div className="list-table__meta">{event.message}</div>
                </div>
                <div className="list-table__meta">{formatDateTime(event.triggered_at)}</div>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </Panel>
  );
}
