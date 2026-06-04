# Demo Roadmap

Snapshot date: April 11, 2026

This roadmap reflects the code that exists in the repo today. The demo stack is already past the original simulation-and-order-lifecycle buildout and now has the operator surfaces needed for a strong live walkthrough.

## Completed Baseline

### Demo simulation and trading loop: implemented

- autonomous demo simulation with catalyst-driven jumps
- simulation controls in the API and settings UI
- market, limit, GTD, and working paper orders with durable SQLite state
- participant-aware matching with model backstop fills
- batch-auction matching support in the backend
- live paper order events and option-book snapshots over WebSocket

### Operator depth already shipped

- position close actions and `Flatten All` from `/portfolio`
- backend risk snapshot via `GET /paper/risk`
- dedicated `/risk` route with stress scenarios and manual what-if analysis
- append-only contract history plus terminal price and ATM-IV charting
- alert config APIs, alert event history, websocket alert stream, and in-app toast delivery

The active roadmap is no longer about making the market feel alive. The active work is about making the demo easier to operate, narrate, and recover during live sessions.

## Active Milestones

### Milestone 1: Trading workflows

Goal: make common position-management flows feel deliberate and demo-safe.

Planned scope:

- Add backend-owned roll execution via `POST /paper/rolls`.
- Keep v1 rolls market-only and limited to the same ticker, strike, and option type with a new option expiry.
- Execute rolls in `Sequential Safe` mode:
  - close the current leg first
  - then attempt the reopen leg
  - preserve the close if the reopen leg fails
- Link close/open fills with shared `roll_id` and `roll_leg` metadata.
- Surface `Roll` beside `Close` on portfolio rows.
- Add backend-computed per-position attribution:
  - `delta_pnl`
  - `theta_pnl`
  - `vega_pnl`
  - `residual_pnl`
  - `attributed_through`

Success criteria:

- A user can roll a position from `/portfolio` without rebuilding either leg manually.
- A failed reopen leg returns a partial-roll result without undoing the successful close.
- Attribution is persisted with each open position and matches marked unrealized P&L within tolerance.

### Milestone 2: Replay and history polish

Goal: turn the existing history layer into a stronger live-demo storytelling surface.

Planned scope:

- Add read-only replay controls to the terminal history panel.
- Support timeframe selection, scrubber navigation, and playback speed controls.
- Keep replay synchronized across underlying price and ATM-IV series.
- Highlight catalyst markers during replay.
- Leave hypothetical replay orders and per-option playback out of scope for this milestone.

Success criteria:

- A user can scrub through a historical window and replay stored market evolution without mutating live state.
- Replay clearly shows price, vol, and catalyst timing on one surface.
- The live terminal remains the source of truth outside the read-only replay controls.

### Milestone 3: Notification polish

Goal: finish the operator notification loop around the alert plumbing that already exists.

Planned scope:

- Expand settings UI for alert CRUD, enable/disable toggles, and recent event history.
- Add optional browser notifications on top of the existing websocket alert stream.
- Keep browser notifications opt-in and limited to sessions where the app is open.
- Do not take on service workers, push delivery, or background execution in this milestone.

Success criteria:

- Operators can manage alerts from settings without using the API directly.
- Recent alert events are visible in the UI even after a refresh.
- Browser notifications only fire after permission is granted and the user opts in.

## Deferred Until After These Milestones

- flexible multi-leg roll templates
- per-option historical playback
- hypothetical replay orders
- replay-mode portfolio simulation
- browser background push delivery
