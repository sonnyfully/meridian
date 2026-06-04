"use client";

import { useState } from "react";

import { AlertsSettingsPanel } from "@/components/settings/alerts-settings-panel";
import { useKalshiStatus } from "@/hooks/useLiveMarkets";
import { useSimulation } from "@/hooks/useSimulation";
import { Badge, Input, Panel, Select, Button } from "@/components/ui/primitives";
import { useSettings } from "@/providers/settings-provider";
import type { SimulationSpeedMultiplier } from "@/types/api";

export function SettingsForm() {
  const { settings, updateSettings } = useSettings();
  const { simulationQuery, startMutation, stopMutation, speedMutation, resetMutation } = useSimulation();
  const kalshiStatusQuery = useKalshiStatus();
  const [apiBaseUrl, setApiBaseUrl] = useState(settings.apiBaseUrl);
  const [paperAccountId, setPaperAccountId] = useState(settings.paperAccountId);
  const simulation = simulationQuery.data;
  const kalshiStatus = kalshiStatusQuery.data;
  const controlsDisabled = !simulation?.enabled;
  const controlsBusy =
    startMutation.isPending || stopMutation.isPending || speedMutation.isPending || resetMutation.isPending;

  function setSpeed(speed: SimulationSpeedMultiplier) {
    void speedMutation.mutateAsync(speed);
  }

  return (
    <div className="settings-page">
      <section className="page-header">
        <div>
          <div className="page-header__eyebrow">Preferences</div>
          <h1 className="page-header__title">Workspace settings.</h1>
          <p className="page-header__body">Connectivity, theme, and density for the Meridian frontend.</p>
        </div>
        <div className="page-header__meta">
          <Badge tone="accent">{settings.theme === "dark" ? "Dark" : "Light"} theme</Badge>
          <Badge tone="default">{settings.density} density</Badge>
        </div>
      </section>

      <Panel title="Connectivity" eyebrow="Network + Account">
        <div className="settings-form">
          <label className="settings-form__field">
            <span>API Base URL</span>
            <Input value={apiBaseUrl} onChange={(event) => setApiBaseUrl(event.target.value)} />
            <span className="settings-form__hint">Used for REST requests and live market streaming.</span>
          </label>
          <label className="settings-form__field">
            <span>Paper Account ID</span>
            <Input value={paperAccountId} onChange={(event) => setPaperAccountId(event.target.value)} />
            <span className="settings-form__hint">Persists your local simulated portfolio namespace.</span>
          </label>
          <div className="settings-form__actions">
            <Button
              onClick={() =>
                updateSettings({
                  apiBaseUrl: apiBaseUrl.trim(),
                  paperAccountId: paperAccountId.trim()
                })
              }
            >
              Save connectivity
            </Button>
          </div>
        </div>
      </Panel>

      <Panel title="Market feed" eyebrow="Live + Demo">
        <div className="settings-form">
          <div className="settings-form__field">
            <span>Kalshi credentials live on the API server</span>
            <span className="settings-form__hint">
              Meridian now signs Kalshi REST and WebSocket requests on the backend when
              <code> MERIDIAN_API_KALSHI_API_KEY_ID </code>
              and
              <code> MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH </code>
              are configured in the API environment. The browser never receives the private key.
            </span>
          </div>
          <div className="settings-form__field">
            <span>Suggested local setup</span>
            <span className="settings-form__hint">
              Copy <code>.env.example</code> to <code>.env</code>, keep
              <code> MERIDIAN_API_MARKET_SOURCE_MODE=live</code>, and point
              <code> MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH</code> at your downloaded Kalshi
              <code>.key</code> file, ideally under <code>.secrets/kalshi.key</code>.
            </span>
          </div>
          {kalshiStatus ? (
            <div className="ticket__preview">
              <div>
                <span>REST base</span>
                <strong>{kalshiStatus.rest_base_url}</strong>
              </div>
              <div>
                <span>Auth</span>
                <strong>{kalshiStatus.auth_configured ? "Configured" : "Missing"}</strong>
              </div>
              <div>
                <span>Socket</span>
                <strong>{kalshiStatus.websocket_connected ? "Connected" : "Idle"}</strong>
              </div>
            </div>
          ) : null}
        </div>
      </Panel>

      <Panel title="Simulation" eyebrow="Demo Controls">
        <div className="settings-form">
          {simulationQuery.isLoading ? <div className="page-message">Loading simulation controls...</div> : null}
          {simulationQuery.isError ? <div className="ticket__error">Unable to load simulation state.</div> : null}
          {simulation ? (
            <>
              <div className="settings-form__field">
                <span>Current state</span>
                <span className="settings-form__hint">
                  {simulation.enabled
                    ? `${simulation.running ? "Running" : "Paused"} in ${simulation.market_source_mode} mode at ${simulation.speed_multiplier}x speed.`
                    : `Simulation is unavailable while market source mode is ${simulation.market_source_mode}.`}
                </span>
                <div className="terminal-top__controls">
                  <Badge tone={simulation.running ? "live" : "warning"}>
                    {simulation.running ? "Running" : "Paused"}
                  </Badge>
                  <Badge tone="default">{simulation.speed_multiplier}x</Badge>
                </div>
              </div>
              <div className="settings-form__field">
                <span>Tick cadence</span>
                <span className="settings-form__hint">
                  Base interval {simulation.base_tick_interval_seconds.toFixed(1)}s. Effective interval{" "}
                  {simulation.effective_tick_interval_seconds.toFixed(1)}s.
                </span>
              </div>
              <div className="settings-form__actions">
                <Button
                  disabled={controlsDisabled || controlsBusy || simulation.running}
                  onClick={() => void startMutation.mutateAsync()}
                >
                  Resume simulation
                </Button>
                <Button
                  variant="secondary"
                  disabled={controlsDisabled || controlsBusy || !simulation.running}
                  onClick={() => void stopMutation.mutateAsync()}
                >
                  Pause simulation
                </Button>
                <Button
                  variant="ghost"
                  disabled={controlsDisabled || controlsBusy}
                  onClick={() => void resetMutation.mutateAsync()}
                >
                  Reset demo markets
                </Button>
              </div>
              <div className="settings-form__actions">
                {[1, 2, 5, 10].map((speed) => (
                  <Button
                    key={speed}
                    variant={simulation.speed_multiplier === speed ? "primary" : "secondary"}
                    disabled={controlsDisabled || controlsBusy}
                    onClick={() => setSpeed(speed as SimulationSpeedMultiplier)}
                  >
                    {speed}x
                  </Button>
                ))}
              </div>
            </>
          ) : null}
        </div>
      </Panel>

      <Panel title="Interface" eyebrow="Appearance + Density">
        <div className="settings-form">
          <label className="settings-form__field">
            <span>Theme</span>
            <Select
              value={settings.theme}
              onChange={(event) => updateSettings({ theme: event.target.value as "light" | "dark" })}
            >
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </Select>
            <span className="settings-form__hint">Dark is the canonical Meridian terminal style; light is retained for secondary review workflows.</span>
          </label>
          <label className="settings-form__field">
            <span>Density</span>
            <Select
              value={settings.density}
              onChange={(event) =>
                updateSettings({ density: event.target.value as "comfortable" | "compact" })
              }
            >
              <option value="comfortable">Comfortable</option>
              <option value="compact">Compact</option>
            </Select>
            <span className="settings-form__hint">Compact trims spacing for denser monitoring sessions.</span>
          </label>
        </div>
      </Panel>

      <AlertsSettingsPanel />
    </div>
  );
}
