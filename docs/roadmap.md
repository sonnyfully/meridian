# Meridian — Implementation Roadmap

**From paper-trading prototype to functional prediction market options marketplace**

Snapshot date: April 10, 2026

---

## Where We Are

Meridian is now past the original prototype stage. The current stack already includes autonomous demo simulation, simulation controls, durable working orders, participant-aware matching, option-book snapshots, and batch-mode backend matching alongside the pricing engine, FastAPI backend, and Next.js frontend.

The active gap is no longer "make the market feel alive." The active gap is operator depth: portfolio actions, explicit risk views, and history tooling that make the live demo easier to use and explain.

---

## Roadmap Structure

Phases 1-3 below are now implemented in the codebase and should be treated as completed baseline work. The active roadmap starts with the Phase 4 family of work and the follow-on items it enables.

| Phase | Focus | Outcome |
|-------|-------|---------|
| 1 | Live simulation | Implemented |
| 2 | Order lifecycle | Implemented |
| 3 | Marketplace mechanics | Implemented |
| 4 | Depth and polish | Active |

---

## Phase 1: Live Market Simulation

**Goal:** Make demo markets move autonomously so the entire system comes alive.

**Why this is first:** Everything downstream — order fills, position marking, WebSocket updates — already works when prices change. The missing input is price movement itself. Once demo contracts drift, the existing repricing triggers fire, chains regenerate, snapshots broadcast, and the frontend updates. This single change transforms the user experience from static to dynamic.

### 1.1 — Simulated price engine for demo contracts

Build a background process in the API runtime that walks demo contract prices through a logit-normal random walk. The math is already in the engine — this is about wiring it into the demo market source.

**Implementation details:**

- Run on a configurable tick interval (default: 5 seconds)
- Apply a logit-space diffusion step: `x_{t+1} = x_t + σ_x * √dt * Z`, where Z ~ N(0,1)
- Map back to price space via sigmoid
- Use per-contract volatility from the existing config/YAML event calendar
- Clamp prices to stay within (0.02, 0.98) to avoid degenerate boundary behavior
- Persist the current simulated price in the market runtime's contract cache so all downstream consumers (chain generation, WebSocket, API endpoints) see the updated price automatically

**Acceptance criteria:**

- Demo contract prices visibly drift on the `/markets` page without user action
- The market terminal's WebSocket connection receives updated chain snapshots as prices move
- The existing repricing threshold logic (`price moves past configured threshold`) triggers correctly from simulated drift
- Portfolio positions mark to market against the moving prices

### 1.2 — Catalyst event simulation

Inject simulated catalyst events that produce discrete price jumps, matching the jump-diffusion model from the research.

**Implementation details:**

- Use the existing YAML event calendar to schedule simulated catalysts
- When a catalyst fires, apply a jump: `x_t → x_t + J` where J ~ N(μ_J, σ²_J) with parameters from config
- After the jump, resume normal diffusion
- The catalyst timeline in the frontend should show events approaching and passing in real time

**Acceptance criteria:**

- A scheduled catalyst produces a visible price jump at the configured time
- The option chain reprices immediately after the jump (the event-signature-change trigger fires)
- Theta inversion behavior is observable in the chain for options spanning an upcoming catalyst

### 1.3 — Simulation controls

Add API endpoints and frontend settings to control the simulation.

**Implementation details:**

- `POST /simulation/start` / `POST /simulation/stop` — start/stop the price walk
- `POST /simulation/speed` — adjust tick interval (1x, 2x, 5x, 10x real-time)
- `POST /simulation/reset` — reset all demo contracts to their seeded starting prices
- Surface these controls in the settings page
- Default behavior: simulation starts automatically when market source is `demo`

**Acceptance criteria:**

- User can pause, resume, and speed up the simulation from the UI
- Resetting clears simulated price history and returns to seeded values
- Speeding up the simulation produces visibly faster price movement and more frequent chain updates

---

## Phase 2: Order Lifecycle

**Goal:** Orders that rest, fill over time, and can be canceled — not just instant model-quote fills.

**Why this is second:** With Phase 1 complete, prices move. Orders can now fill when the market reaches them rather than filling instantly at the current quote. This is the single biggest upgrade to trading realism.

### 2.1 — Order state machine

Extend the paper trading system with a proper order lifecycle.

**New order states:**

```
submitted → accepted → working → [partially_filled] → filled
                                                      → canceled
                         → rejected
```

**Implementation details:**

- Add an `orders` table to SQLite: order_id, account_id, ticker, expiry, strike, option_type, side, order_type, limit_price, quantity, filled_quantity, status, created_at, updated_at
- Support order types: `market` (fill at current quote, existing behavior), `limit` (rest until price reached), `GTC` (good til canceled), `GTD` (good til date)
- Market orders fill immediately against the current chain (preserving existing behavior)
- Limit orders are persisted with status `working` and checked on each chain refresh
- Add `GET /paper/orders` — list working and recent orders for an account
- Add `DELETE /paper/orders/{order_id}` — cancel a working order
- Add `PATCH /paper/orders/{order_id}` — modify price/quantity on a working order

**Acceptance criteria:**

- A limit buy at a price below the current ask is accepted and sits in `working` status
- When the simulated market moves and the ask drops to or below the limit price, the order fills
- Filled orders appear in the portfolio's fill history with the actual fill price
- Canceled orders move to `canceled` status and release any reserved margin
- The order ticket in the frontend shows order type selection (market vs limit)

### 2.2 — Order matching against chain refreshes

Build a matching loop that checks working orders on every chain recomputation.

**Implementation details:**

- On each chain refresh for a given ticker, query all `working` orders for that ticker
- For each working order, find the corresponding option in the refreshed chain
- Buy limit orders fill when the chain's ask ≤ limit price
- Sell limit orders fill when the chain's bid ≥ limit price
- Fill at the limit price (not the chain price — this simulates price improvement)
- Run the same pre/post trade risk checks that exist for market orders
- Broadcast fill notifications over WebSocket to connected clients

**Acceptance criteria:**

- A limit order placed away from the market fills automatically when the simulated price moves enough
- Multiple working orders on the same option fill independently based on their limit prices
- Risk checks still gate fills — an order that would breach risk limits is rejected at fill time (status → `rejected` with reason)

### 2.3 — Working orders in the frontend

Surface working orders in the terminal and portfolio.

**Implementation details:**

- Add a "Working Orders" section to the right column of the market terminal, below the blotter
- Show each working order's ticker, strike, expiry, side, limit price, quantity, status, and time since submission
- Add cancel and modify buttons inline
- Add order status toasts/notifications when a working order fills
- On the portfolio page, add a "Working Orders" tab alongside positions and fills
- The order ticket should default to `limit` order type and pre-fill the limit price with the current bid (for sells) or ask (for buys)

**Acceptance criteria:**

- Working orders are visible in both the terminal and portfolio views
- Canceling an order from the UI updates status immediately
- Fill notifications appear without requiring a page refresh (WebSocket or polling)

### 2.4 — Order validation and margin reservation

Ensure margin is reserved at order submission, not just at fill.

**Implementation details:**

- When a sell limit order is submitted, reserve margin (1 - K for calls, K for puts) immediately
- Reserved margin reduces available cash for subsequent orders
- If the order is canceled, release the reserved margin
- If the order fills, convert reserved margin to the position's margin requirement
- Buy orders reserve the limit price × quantity as cash hold
- Reject orders where insufficient cash/margin is available at submission time

**Acceptance criteria:**

- Submitting a sell order visibly reduces available cash by the margin requirement
- Canceling releases the hold
- Two orders that would collectively exceed available margin — the second is rejected at submission

---

## Phase 3: Marketplace Mechanics

**Goal:** Multiple participants interacting through a shared order book.

**Why this is third:** Phases 1 and 2 give a single user a realistic trading experience against a simulated market. Phase 3 adds the marketplace dimension — orders from different accounts interact.

### 3.1 — Shared order book

Build a central order book where limit orders from all paper accounts rest and can match against each other.

**Implementation details:**

- Create an in-memory order book per option series (ticker + expiry + strike + type), backed by the SQLite orders table for durability
- Price-time priority: best price first, earliest order first at same price
- When a new order arrives:
  1. Check if it crosses any resting orders on the opposite side
  2. If yes, match at the resting order's price (the maker gets their price)
  3. Fill both sides, update both portfolios
  4. If the incoming order is not fully filled, rest the remainder
  5. If no cross, rest the full order
- The model-quoted bid/ask from the chain acts as a backstop market maker — if no resting orders exist on the opposite side, the model quote fills the order (preserving current behavior)
- Expose the order book state via `GET /paper/book/{ticker}/{expiry}/{strike}/{type}` — returns resting bids and asks with aggregated quantities at each price level

**Acceptance criteria:**

- Account A places a limit sell at $0.06. Account B places a limit buy at $0.06. The orders match, both portfolios update.
- If no counterparty exists, the model quote fills the order as before
- The order book endpoint returns visible depth (price levels and quantities)

### 3.2 — Order book display in the frontend

Show the live order book alongside the quote ladder.

**Implementation details:**

- Replace or augment the existing quote ladder with a depth-of-book view showing resting bid/ask quantities at each price level
- Distinguish between model-quoted depth (the pricing engine's bid/ask) and participant-posted depth
- Color-code: model quotes in one shade, participant orders in another
- Update on each chain refresh or when order book state changes

**Acceptance criteria:**

- The quote ladder shows resting participant orders alongside model quotes
- Placing an order visibly adds to the displayed depth
- Fills visibly reduce depth

### 3.3 — Batch auction mode

Implement periodic batch auctions as an alternative to continuous matching, per the microstructure research.

**Implementation details:**

- Configurable per-contract: continuous or batch mode
- In batch mode, orders accumulate during a window (default: 15 minutes, 5 minutes near catalysts)
- At window close, compute the clearing price that maximizes matched volume
- All fills execute at the single clearing price
- During the accumulation window, show indicative clearing price and matched volume
- Transition rule: switch to continuous when average inter-auction volume exceeds a configurable threshold (default: 100 contracts)

**Acceptance criteria:**

- In batch mode, orders submitted during the window do not fill immediately
- At auction close, all crossable orders fill at a single clearing price
- The frontend shows a countdown to the next auction and indicative clearing metrics
- Continuous mode still works as before for contracts configured for it

---

## Phase 4: Depth and Polish

**Goal:** Portfolio management tools, historical analysis, and risk visualization that make the platform useful for extended sessions.

### 4.1 — Position management

Make it easy to manage and close positions without navigating back to the terminal.

**Implementation details:**

- Add a "Close Position" button on each position row in the portfolio page
- Clicking it opens a modal pre-filled with an opposing market or limit order
- Add "Flatten All" to close all positions at market
- Add "Roll" functionality: close a position in one expiry and open in another, surfaced as a single action
- Show P&L attribution per position: how much came from delta (price movement), theta (time decay), and vega (vol change) since entry

**Acceptance criteria:**

- A position can be closed from the portfolio page in two clicks (close button → confirm)
- P&L attribution is visible per position and updates as the market moves
- Rolling a position creates two fills (close old, open new) linked by a roll ID

### 4.2 — Historical playback

Use the stored snapshot history to let users replay past market behavior.

**Implementation details:**

- Add a "Replay" mode accessible from the market terminal
- In replay mode, the terminal steps through historical snapshots at configurable speed
- Users can place hypothetical orders during replay and see simulated fills
- Show a timeline scrubber for navigating to specific dates/events
- Highlight catalyst events on the timeline

**Acceptance criteria:**

- A user can select a past date range and watch the market evolve
- Hypothetical orders placed during replay show simulated P&L
- Catalyst events are marked on the replay timeline

### 4.3 — Risk dashboard

Build a dedicated risk view for portfolio-level analysis.

**Implementation details:**

- New route: `/risk`
- Show portfolio Greeks (delta, gamma, vega, theta) as gauges against the configured risk limits
- Show margin utilization: reserved margin / total equity
- "What-if" scenario panel: slider to move a contract's price and see the portfolio impact in real time
- Concentration visualization: treemap showing exposure by contract and by event category
- Stress scenarios: pre-built scenarios (e.g., "all contracts move 10% toward resolution", "catalyst produces 2σ jump") showing portfolio P&L impact

**Acceptance criteria:**

- Risk dashboard reflects current portfolio state and updates as the market moves
- What-if slider produces real-time P&L / Greeks changes
- Stress scenarios show bounded loss/gain for each pre-built scenario

### 4.4 — Enhanced chart history

Build price and vol charts from the stored historical snapshots.

**Implementation details:**

- Add a chart panel to the market terminal (above or alongside the vol surface)
- Use Lightweight Charts (already in the frontend stack) for price history
- Show: underlying price over time, implied vol over time, option price over time for the selected option
- Overlay catalyst events as vertical markers
- Support multiple timeframes (1h, 4h, 1d, 1w)

**Acceptance criteria:**

- Price chart shows continuous history built from stored snapshots
- Vol chart shows ATM implied vol evolution
- Catalyst events appear as labeled markers on the time axis
- Timeframe switching works without a full data reload

### 4.5 — Alerting and notifications

Add configurable alerts for price levels, fills, and risk events.

**Implementation details:**

- Alert types: price crosses a level, option chain reprices, working order fills, risk limit breached, catalyst approaching (configurable lead time)
- Alerts delivered as: in-app toast notifications, optional browser notifications (if permitted)
- Alert management UI in settings: create, edit, delete, toggle alerts
- Persist alert configs in SQLite per account

**Acceptance criteria:**

- A user can set a price alert and receive a notification when the simulated price crosses the level
- Fill notifications work without the terminal being open (portfolio-level alerts)
- Risk limit breach alerts fire before the limit is hit (at the warning threshold, e.g., 80%)

---

## Implementation Notes

### Sequencing within phases

Each phase's tasks are listed in recommended implementation order. Within a phase, earlier tasks enable later ones, but partial completion is still valuable. For example, Phase 2.1 (order state machine) is useful even without 2.2 (matching loop) — users can at least see and cancel working orders.

### What's explicitly out of scope

The following are not on this roadmap. They become relevant only after the paper-trading marketplace is compelling:

- Authenticated Kalshi trading / real-money execution
- User authentication / multi-user backend sessions
- Cloud deployment / external database migration
- Algorithmic execution tooling / API for bots
- Real order book infrastructure (Redis, dedicated matching engine process)
- Regulatory compliance buildout (KYC/AML, fund segregation)

### Testing strategy

Each phase should include:

- Unit tests for new engine/API logic (order state machine, matching, simulation)
- Integration tests that run the full loop (simulate price → trigger reprice → check order fill → verify portfolio)
- Manual smoke testing via the frontend in demo mode
- Regression tests on existing functionality (paper orders, chain generation, WebSocket)

### Configuration

New configuration values introduced by this roadmap:

| Config | Phase | Default | Description |
|--------|-------|---------|-------------|
| `SIMULATION_TICK_INTERVAL_MS` | 1.1 | 5000 | Price walk tick interval |
| `SIMULATION_SPEED_MULTIPLIER` | 1.3 | 1.0 | Simulation speed multiplier |
| `SIMULATION_AUTO_START` | 1.3 | true | Start simulation on boot in demo mode |
| `ORDER_DEFAULT_TYPE` | 2.1 | limit | Default order type in the UI |
| `ORDER_MAX_WORKING_PER_ACCOUNT` | 2.1 | 50 | Max concurrent working orders |
| `MATCHING_MODE` | 3.3 | continuous | `continuous` or `batch` |
| `BATCH_AUCTION_INTERVAL_MINUTES` | 3.3 | 15 | Batch window duration |
| `BATCH_AUCTION_CATALYST_INTERVAL_MINUTES` | 3.3 | 5 | Window near catalysts |
| `CONTINUOUS_TRANSITION_THRESHOLD` | 3.3 | 100 | Volume threshold to switch to continuous |

---

## Milestone Summary

| Milestone | What you can do after this |
|-----------|---------------------------|
| Phase 1 complete | Watch markets move, see chains reprice in real time, observe theta inversion around catalysts, watch positions mark to market automatically |
| Phase 2 complete | Place limit orders that rest and fill over time, manage working orders, see margin reserved and released, get fill notifications |
| Phase 3 complete | Trade against other paper accounts, see order book depth, participate in batch auctions, experience a functional marketplace |
| Phase 4 complete | Close positions in two clicks, replay historical markets, stress-test your portfolio, set alerts, analyze P&L attribution |
