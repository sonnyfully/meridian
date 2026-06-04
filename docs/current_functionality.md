# Current System Functionality

Snapshot date: April 10, 2026

This document describes the functionality that is currently implemented in Meridian today. It is intended to be a practical system reference, not a product vision document. Everything below is based on the code that exists in the repository now.

## 1. System Overview

Meridian is currently a working local stack with three main layers:

- `packages/engine`: the pricing, volatility, event, and risk engine for options on prediction-market contracts
- `packages/api`: a FastAPI backend that exposes contract discovery, option-chain generation, volatility surfaces, catalyst events, paper trading, and a live WebSocket stream
- `packages/web`: a Next.js frontend that presents a market watchlist, market terminal, paper portfolio, and settings interface

The current system is designed around Kalshi-style binary event contracts where the underlying price is a probability in `(0, 1)`.

## 2. Core Pricing Engine

### 2.1 Contract resolution and market selection

The engine can resolve a contract in three ways:

- by market ticker
- by series ticker
- automatically by trying a market ticker first, then a series ticker

When resolving a series, the engine:

- pulls all open, unresolved contracts in the series
- optionally filters them through configured liquidity/spread constraints from `config/contracts.yaml`
- chooses the best eligible contract using open interest, volume, and resolution ordering

Tracked series are currently driven by config and focus on:

- `KXFEDDECISION`
- `KXCPI`
- `KXGDP`

### 2.2 Expiry generation

The engine generates option expiries automatically from the underlying contract resolution date. The schedule adapts to remaining time:

- long-dated markets use monthly expiries
- medium-dated markets use weekly expiries
- short-dated markets use Monday/Wednesday/Friday or daily expiries

All expiries are filtered by a configurable safety buffer so options cannot expire too close to the underlying resolution.

### 2.3 Strike generation

The engine generates a shifted strike grid centered around the current underlying probability. It supports two profiles:

- `trading`: a tighter, execution-oriented strike set
- `dashboard`: a denser, visualization-oriented strike set

The grid is clamped to stay within valid bounded-probability limits.

### 2.4 Volatility and event inputs

The engine currently builds volatility using:

- a base volatility estimate from stored historical mid-prices when enough history exists
- a cold-start fallback volatility when history is insufficient
- configured event-calendar inputs from the YAML event calendar
- a full volatility surface generated across strikes and expiries

The system also returns catalyst events relevant to the current market window.

### 2.5 Pricing models

The engine currently supports three pricing regimes:

- `logit_normal`: the default quote-generation model for most of the surface
- `jump_diffusion`: used as a reference-price overlay when events matter or when an option is out of the money
- `terminal_mixture`: used when the option is in the terminal regime close to resolution

For each option in a chain, the engine returns:

- theoretical price
- bid and ask derived from configurable quoting spreads
- Greeks
- implied volatility
- cumulative variance
- lifecycle phase
- pricing timestamp
- validation result
- optional reference price and reference model

### 2.6 Validation and recomputation

The engine validates generated chains for pricing consistency and marks each option with `validation_passed`.

The API/runtime layer only recomputes chains when needed. A chain is refreshed when one of these conditions is met:

- the underlying ticker changes
- the underlying price moves past a configured repricing threshold
- a configured repricing interval has elapsed
- the catalyst-event signature changes

### 2.7 Historical storage

The engine appends observed contract snapshots into the history store. That history is used to:

- estimate base volatility
- preserve a local record of market snapshots over time

At present, historical snapshots are stored locally under the configured history root.

## 3. Market Data Sources

The backend supports three market-source modes:

- `live`: only use Kalshi public endpoints
- `demo`: only use a local seeded demo market universe
- `auto`: try live Kalshi first and fall back to demo markets when live discovery fails or returns empty

### 3.1 Live mode

Live mode uses Kalshi public market endpoints and WebSockets for:

- contract discovery
- market lookup by ticker
- series listing
- real-time updates via a Kalshi WebSocket bridge (`KalshiRealtimeBridge`)

Current implementation uses public endpoints only. Browsing markets and generating surfaces/chains does not require authenticated Kalshi API keys.

### 3.2 Demo mode

Demo mode provides a deterministic local market set so the system is testable even when:

- Kalshi is unavailable
- DNS/network access is restricted
- Kalshi rate limits requests
- tracked live series are temporarily empty

The seeded demo universe includes a full curated watchlist for filming and offline testing:

- Fed decision
- CPI
- CPI range
- core CPI
- GDP
- nonfarm payrolls
- 2028 presidential winner
- 2028 Republican nominee
- 2028 Democratic nominee
- LA mayor first-round outcome

These demo contracts are shaped to behave like live tracked markets and flow through the same engine/API/frontend paths.

## 4. API Backend

The FastAPI app currently exposes:

### 4.1 Health and readiness

- `GET /healthz`
- `GET /readyz`

`/readyz` reflects whether the market runtime has started and loaded tracked contracts.

### 4.2 Contract discovery

- `GET /contracts`
- `GET /contracts/{ticker}`

`GET /contracts` returns the current tracked market set. It can also return all open contracts for a specific series via `series_ticker`.

### 4.3 Analytics and pricing

- `GET /contracts/{ticker}/options`
- `GET /contracts/{ticker}/vol-surface`
- `GET /contracts/{ticker}/events`

These endpoints expose the engine’s option-chain, vol-surface, and catalyst-event outputs. Option-chain and vol-surface support both `trading` and `dashboard` profiles.

### 4.4 Paper trading

- `GET /paper/portfolio`
- `POST /paper/orders`

Paper trading is account-scoped via the `X-Paper-Account-Id` header.

`POST /paper/orders` currently supports market-at-current-model-quote paper fills. When an order is submitted, the backend:

- refreshes the account portfolio
- regenerates or reuses the relevant option chain
- finds the selected option in the current chain
- fills buys at ask and sells at bid
- runs pre/post trade simulation and risk logic
- persists the updated account state
- refreshes marked positions across all affected underlyings

If a fill fails risk or consistency checks, the API returns a conflict response instead of silently forcing the trade through.

### 4.5 WebSocket streams

The API currently exposes multiple WebSocket feeds:

- `WS /ws/price-stream?ticker=...&profile=...`: Full-chain option snapshot stream (sends immediate snapshot on connect, then refreshes).
- `WS /ws/paper-book?ticker=...&expiry=...&strike=...&option_type=...`: Selected-option paper order book stream.
- `WS /ws/paper-events?account_id=...`: Account-scoped paper order event stream updating live fills and portfolio state.

### 4.6 Simulation controls

In `demo` mode, time and prices can be simulated. The API exposes simulation controls via REST:
- `GET /simulation`: Retrieve current simulation state.
- `POST /simulation/start`: Start the simulation.
- `POST /simulation/stop`: Stop the simulation.
- `POST /simulation/speed`: Set multiplier (e.g., 1x, 2x, 5x, 10x).
- `POST /simulation/reset`: Reset simulation state.

## 5. Market Runtime and Caching

The API has an in-memory market runtime that provides:

- tracked contract caching
- option-chain caching by `(ticker, profile)`
- polling for tracked contracts on a fixed interval
- WebSocket subscription management
- snapshot broadcasting to active subscribers

This means the backend is not recomputing every chain on every request if nothing important changed.

## 6. Paper Trading and Portfolio State

### 6.1 Persistence

Paper trading state is stored durably in SQLite.

Each paper account stores:

- the full paper portfolio
- day-start equity
- the day-start date
- created/updated timestamps

Accounts are created lazily on first access.

### 6.2 Portfolio contents

The current paper portfolio model tracks:

- positions
- fills
- cash
- reserved margin
- realized P&L
- unrealized P&L
- aggregate delta/gamma/vega/theta
- concentration by contract
- concentration by category
- warning messages
- last-updated time

### 6.3 Portfolio refresh behavior

When a portfolio is refreshed, the system:

- fetches relevant dashboard chains for held positions
- updates mark prices
- recomputes unrealized P&L
- recomputes aggregate Greeks
- recomputes concentration metrics
- recomputes reserved margin
- carries warnings when a position cannot be re-marked from available chains

## 7. Frontend Functionality

The frontend currently has four routes:

- `/` redirects to `/markets`
- `/markets`
- `/markets/[ticker]`
- `/portfolio`
- `/settings`

### 7.1 Markets page

The markets landing page currently provides:

- a hero summary for the tracked market universe
- a horizontal market tape for quick scanning
- overview/radar metrics across tracked markets
- watchlist-style market rows
- contract cards with:
  - probability
  - bid/ask
  - mean implied volatility estimate
  - upcoming catalyst count
  - open interest
  - resolution date
  - probability band visualization
  - link into the detailed terminal

If no markets are available, the page shows an explicit empty-state message instead of a blank shell.

### 7.2 Market terminal

The market terminal is the main interaction surface. It currently includes:

- underlying contract header with spot, bid/ask, OI, update time, and the live Kalshi underlying orderbook (market depth)
- live connection status indicator from the WebSocket stream
- a market tape for cross-market navigation
- profile toggles:
  - `trading`
  - `dashboard`
- display mode toggles:
  - probability
  - cents
- emphasis toggles:
  - balanced
  - calls
  - puts

The terminal layout currently contains:

#### Left column

- tracked market selector
- catalyst timeline showing scheduled events and expiries after each catalyst

#### Center column

- expiry ladder / term-structure strip
- full option-chain table

The option-chain table allows option selection and displays:

- call and put prices
- bid/ask
- delta
- theta
- reference-price badges
- theta inversion badges
- in-the-money highlighting

#### Right column

- executable quote ladder for the selected option
- order ticket
- working orders panel
- payoff diagram
- Greeks panel
- ticker-specific blotter showing positions and recent fills for the current market
- paper portfolio pulse

#### Bottom section

- volatility-surface heatmap and smile slice
- narrative analytics panel

### 7.3 Option selection and terminal state

Selected option state is URL-driven. The terminal preserves selection and view state via query parameters for:

- expiry
- strike
- option type
- profile
- display mode
- emphasis mode

This makes the terminal state linkable and refresh-safe.

### 7.4 Order staging and submission

The current order ticket supports:

- buy vs sell side selection
- quantity entry
- model fill preview
- estimated premium preview
- submit paper order action
- success and error states

Submitted orders invalidate the relevant cached portfolio and chain queries on the frontend.

### 7.5 Portfolio page

The portfolio page currently provides:

- headline metrics for cash, reserved margin, realized P&L, unrealized P&L, daily P&L, and day-start equity
- portfolio Greek summaries
- warnings/circuit-breaker-related messages when present
- positions list with deep links back into the corresponding market terminal selection
- fill history

### 7.6 Settings page

The settings page currently supports:

- changing the API base URL
- changing the paper account ID
- changing theme
- changing density
- explaining the current market-feed modes and when Kalshi auth is or is not needed

Settings are persisted in browser local storage.

## 8. Frontend State and Data Fetching

The frontend uses React Query for:

- contract discovery
- option-chain fetching
- vol-surface fetching
- catalyst-event fetching
- paper-portfolio fetching
- order submission mutation

It also maintains a WebSocket client for live full-chain snapshots with reconnect behavior and status states:

- `live`
- `reconnecting`
- `stale`
- `offline`

## 9. Configuration

The system is currently driven by YAML config for:

- tracked contract series
- event calendar
- risk limits
- pricing and option-chain behavior

Runtime environment variables currently control:

- API CORS
- Kalshi base URL
- market-source mode
- history root
- SQLite DB path
- frontend API base URL

## 10. What You Can Do With the System Today

Today, you can:

- run the full local stack
- browse tracked prediction-market contracts
- use either live public Kalshi discovery or a built-in demo market feed
- inspect catalyst timelines for tracked markets
- generate and view option chains for a market
- inspect Greeks, payoff shape, and volatility surface
- switch between trading and dashboard chain profiles
- receive live chain refreshes over WebSocket
- submit simulated paper market and limit orders
- rest working orders in the shared paper book and modify or cancel them
- trade against other paper accounts when participant liquidity crosses
- inspect option-book depth and batch-auction state for the selected option
- maintain separate paper portfolios by account ID
- inspect marked positions, fills, P&L, margin, and aggregate Greeks

## 11. Current Boundaries and Non-Implemented Areas

The current system does not yet provide:

- authenticated Kalshi trading/account integration
- real-money execution
- user authentication
- multi-user backend auth/session management
- a dedicated risk dashboard route
- advanced chart history UI built from stored snapshots
- replay or historical playback tooling
- algorithmic execution tooling
- alerting/notifications
- external database or cloud deployment plumbing in this repo

The system is best understood today as:

- a functional options analytics and paper-trading stack for prediction-market underlyings
- with live-or-demo market sourcing
- a working API
- a credible operator-style frontend terminal
- and durable local simulated portfolio state

## 12. Recommended Usage Right Now

For reliable local testing:

- use `MERIDIAN_API_MARKET_SOURCE_MODE=demo` if you want guaranteed seeded markets
- use `MERIDIAN_API_MARKET_SOURCE_MODE=auto` if you want live Kalshi discovery first with safe fallback

For normal development:

- run `npm run dev`
- open `/markets`
- choose a market
- inspect the chain and surface
- stage and submit paper orders
- review impact in `/portfolio`

This is the current implemented system surface as of the snapshot date above.
