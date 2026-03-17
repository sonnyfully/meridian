# Meridian — Pricing Engine Context File

**Project Name:** Meridian — The first options platform for prediction markets.

**Purpose:** This is the authoritative reference for building the core pricing engine (Layer 2) of a prediction market options platform. Hand this file to your coding agent along with the theoretical documents. It describes *what* to build, *why*, and the *exact specifications* — but not *how* to write the code.

**Last Updated:** March 2026

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Repository Structure](#2-repository-structure)
3. [Layer 2: Pricing Engine — Complete Specification](#3-layer-2-pricing-engine)
4. [Data Flow & Integration Points](#4-data-flow)
5. [Validation & Testing Requirements](#5-validation)
6. [Performance Requirements](#6-performance)
7. [Configuration & Constants](#7-configuration)
8. [Build Order & Milestones](#8-build-order)
9. [Future Layers (Out of Scope for Now)](#9-future-layers)

---

## 1. Project Overview

### What We're Building

An options pricing and trading platform for prediction market contracts. The underlying assets are binary event contracts (e.g., "Will the Fed cut rates in June?") that trade on platforms like Kalshi, with prices p ∈ (0, 1) representing implied probabilities.

We are building options (calls and puts) on these contracts. A call with strike K pays max(p_TO - K, 0) at option expiry. A put pays max(K - p_TO, 0).

### Business Model (Version B — "You Are the House")

The platform acts as the sole market maker. Every option trade is between the user and our platform. We quote bids and offers using our pricing engine, manage risk through delta-hedging in the underlying, and profit from the bid-ask spread plus any systematic edge from superior volatility estimation.

This means the pricing engine isn't just an analytics tool — it's the core of the business. Every dollar of P&L flows through it.

### What Makes This Different from Equity Options

Five structural differences that the engine must handle:

1. **Bounded prices.** p ∈ (0, 1), not (0, ∞). Black-Scholes doesn't apply. We use the logit transform to map to unbounded space.
2. **Finite lifespan.** Every contract resolves at a hard date T_E. Options must expire before resolution: T_O < T_E.
3. **Bimodal terminal distribution.** Near resolution, prices don't converge to a point — they split toward 0 and 1. The standard model breaks down within ~7 days of resolution.
4. **Event-driven volatility.** Vol spikes around catalysts (FOMC meetings, CPI releases, debates), not quarterly earnings. The vol term structure is calendar-driven and non-monotonic.
5. **No cost of carry.** No dividends, no borrow cost. The risk-free rate is nearly irrelevant for short-dated options.

### Target Contracts for v0.1

Focus on Kalshi macro/economics contracts:

- **Fed rate decisions** (series: `KXFEDDECISION`) — highest priority. FOMC meetings are perfect catalysts with known dates.
- **CPI/Inflation** (series: `KXCPI`) — monthly releases, regular catalyst events, good for demonstrating theta inversion.
- **GDP** (series: `KXGDP`) — quarterly releases, longer-dated options.
- **2026 Midterm elections** — long-dated, high open interest, good for demonstrating full option lifecycle.

Expand to other categories only after the engine is validated on these.

---

## 2. Repository Structure

Monorepo. The pricing engine and frontend are tightly coupled — they share contract schemas, configuration, and type definitions. Separate repos create unnecessary coordination overhead for a small team.

```
meridian/
├── README.md
├── .gitignore
├── .env.example                    # API keys, config (never committed)
├── docker-compose.yml              # Local dev environment
│
├── packages/
│   ├── engine/                     # Layer 2: The pricing engine (Python)
│   │   ├── pyproject.toml
│   │   ├── README.md
│   │   │
│   │   ├── src/
│   │   │   ├── pm_options/         # Main package
│   │   │   │   ├── __init__.py
│   │   │   │   │
│   │   │   │   ├── core/           # Pure math — no I/O, no side effects
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── transforms.py       # Logit/sigmoid, Jacobians
│   │   │   │   │   ├── pricer.py           # Gauss-Hermite quadrature pricer
│   │   │   │   │   ├── greeks.py           # Delta, gamma, vega, theta, rho
│   │   │   │   │   ├── volatility.py       # EWMA estimator, event vol, decomposition
│   │   │   │   │   ├── vol_surface.py      # SABR adaptation, smile fitting
│   │   │   │   │   ├── jump_diffusion.py   # Monte Carlo with compound Poisson jumps
│   │   │   │   │   ├── terminal.py         # Mixture model for terminal regime
│   │   │   │   │   └── validation.py       # No-arbitrage checks, boundary conditions
│   │   │   │   │
│   │   │   │   ├── models/         # Data structures and schemas
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── contract.py         # Underlying PM contract representation
│   │   │   │   │   ├── option.py           # Option definition (strike, expiry, type)
│   │   │   │   │   ├── option_chain.py     # Full chain: grid of options per underlying
│   │   │   │   │   ├── greeks_result.py    # Greeks output container
│   │   │   │   │   ├── vol_params.py       # Volatility parameters and event calendar
│   │   │   │   │   └── pricing_result.py   # Complete pricing output
│   │   │   │   │
│   │   │   │   ├── data/           # External data integration
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── kalshi_client.py    # Kalshi REST API client
│   │   │   │   │   ├── kalshi_ws.py        # Kalshi WebSocket client (v2)
│   │   │   │   │   ├── market_data.py      # Normalized market data interface
│   │   │   │   │   ├── history.py          # Historical price/trade storage & retrieval
│   │   │   │   │   └── event_calendar.py   # Scheduled catalysts (FOMC, CPI, etc.)
│   │   │   │   │
│   │   │   │   ├── risk/           # Risk management (shared by paper & real trading)
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── portfolio.py        # Position tracking, portfolio Greeks
│   │   │   │   │   ├── margin.py           # Margin calculator (full collateralization)
│   │   │   │   │   ├── limits.py           # Position limits, concentration checks
│   │   │   │   │   ├── pnl.py              # P&L computation (realized + unrealized)
│   │   │   │   │   └── circuit_breakers.py # Halt logic, spread widening triggers
│   │   │   │   │
│   │   │   │   └── engine.py       # Orchestrator: ties core + data + risk together
│   │   │   │                       # "Give me the full option chain for KXFEDDECISION"
│   │   │   │
│   │   │   └── scripts/            # CLI utilities
│   │   │       ├── run_pricer.py           # Price a single option from CLI
│   │   │       ├── generate_chain.py       # Generate full option chain for a contract
│   │   │       ├── backtest_vol.py         # Backtest vol estimates vs realized
│   │   │       └── validate_model.py       # Run full no-arbitrage test suite
│   │   │
│   │   └── tests/
│   │       ├── conftest.py                 # Shared fixtures
│   │       ├── test_transforms.py
│   │       ├── test_pricer.py              # Test against known values from research paper
│   │       ├── test_greeks.py
│   │       ├── test_volatility.py
│   │       ├── test_validation.py          # Exhaustive no-arbitrage checks
│   │       ├── test_terminal.py
│   │       ├── test_jump_diffusion.py
│   │       ├── test_kalshi_client.py
│   │       └── test_integration.py         # End-to-end: Kalshi data → option chain
│   │
│   ├── api/                        # Layer 4: FastAPI server (Python)
│   │   ├── pyproject.toml
│   │   ├── src/
│   │   │   └── pm_options_api/
│   │   │       ├── __init__.py
│   │   │       ├── main.py                 # FastAPI app
│   │   │       ├── routes/
│   │   │       │   ├── contracts.py        # GET /contracts, GET /contracts/{ticker}
│   │   │       │   ├── options.py          # GET /contracts/{ticker}/options
│   │   │       │   ├── vol_surface.py      # GET /contracts/{ticker}/vol-surface
│   │   │       │   ├── events.py           # GET /contracts/{ticker}/events
│   │   │       │   └── paper_trading.py    # POST /paper/orders, GET /paper/portfolio
│   │   │       ├── ws/
│   │   │       │   └── price_stream.py     # WebSocket: real-time price updates
│   │   │       └── deps.py                 # Dependency injection (engine instance, etc.)
│   │   └── tests/
│   │
│   └── web/                        # Layer 5: Frontend (React/TypeScript) — FUTURE
│       ├── package.json
│       ├── tsconfig.json
│       ├── src/
│       │   ├── components/
│       │   │   ├── OptionChain/            # The main option chain table
│       │   │   ├── PayoffDiagram/          # Bounded payoff visualizer
│       │   │   ├── VolSurface/             # 3D vol surface visualization
│       │   │   ├── EventCalendar/          # Catalyst timeline
│       │   │   ├── ProbabilityView/        # Probability-framed toggle
│       │   │   └── GreeksPanel/            # Greeks display with theta inversion flag
│       │   ├── hooks/
│       │   │   ├── useOptionChain.ts
│       │   │   ├── usePriceStream.ts       # WebSocket hook
│       │   │   └── usePaperPortfolio.ts
│       │   └── types/                      # Shared types (mirrors engine models)
│       └── tests/
│
├── config/
│   ├── contracts.yaml              # Which contracts to track, liquidity thresholds
│   ├── events.yaml                 # Event calendar (FOMC dates, CPI releases, etc.)
│   ├── risk_limits.yaml            # Position limits, delta limits, circuit breakers
│   └── pricing.yaml                # Model parameters: EWMA half-life, quadrature nodes, etc.
│
├── data/                           # Local data storage (gitignored)
│   ├── historical/                 # Historical price data from Kalshi
│   └── cache/                      # Cached pricing results
│
├── docs/
│   ├── architecture.md             # System architecture overview
│   ├── pricing-model.md            # Summary of the math (references full papers)
│   ├── api-spec.md                 # API endpoint documentation
│   └── risk-framework.md           # Risk management rules
│
└── research/                       # Reference papers and notebooks
    ├── papers/                     # The four project documents + comprehensive report
    └── notebooks/                  # Jupyter notebooks for exploration/calibration
```

### Key Design Principles of This Structure

**`core/` has zero dependencies on I/O.** Every function in `core/` takes numbers in and returns numbers out. No API calls, no database reads, no file I/O. This means the pricing math is testable in complete isolation and can be used from any context (API server, CLI script, Jupyter notebook, backtest harness).

**`models/` defines the vocabulary.** Every data structure that flows through the system is defined here. The engine, API, and frontend all speak in terms of these types.

**`data/` handles all external communication.** Kalshi API client, historical data storage, event calendar. Everything that touches the outside world lives here.

**`risk/` is separate from `core/`.** Risk management (position tracking, margin, limits) is stateful and depends on current positions. Core pricing is stateless and pure.

**`engine.py` is the orchestrator.** It's the single entry point that wires everything together: "pull current price from Kalshi, estimate vol, generate option chain, compute Greeks, run validation, return result." Other layers (API, scripts) only talk to the engine, never to core modules directly.

**Config is YAML, not code.** Model parameters, risk limits, contract lists, and event calendars are externalized. Changing the EWMA half-life or adding a new FOMC date shouldn't require a code change.

---

## 3. Layer 2: Pricing Engine — Complete Specification

This is the detailed spec for every module in `packages/engine/`.

### 3.1 Core Transforms (`core/transforms.py`)

This module provides the mathematical foundation everything else builds on. It contains the logit transform, its inverse (sigmoid), and related utility functions.

**Logit transform.** Maps bounded price p ∈ (0, 1) to unbounded logit space x ∈ (-∞, +∞):

    x = logit(p) = ln(p / (1 - p))

Must handle edge cases gracefully: p = 0, p = 1, and values very close to boundaries. Clamp inputs to a safe range like [1e-10, 1 - 1e-10] to avoid log(0) or division by zero.

**Sigmoid (inverse logit).** Maps logit space back to price space:

    p = sigmoid(x) = 1 / (1 + exp(-x))

Must be numerically stable for very large |x| values (avoid overflow in exp).

**Jacobian.** The derivative dp/dx = p(1 - p). This is used constantly — for converting between logit-space and price-space volatility, for delta computation, and for the pricing integral. It's maximized at p = 0.5 and vanishes at the boundaries.

**Price-space ↔ logit-space volatility conversion:**

    σ_p = p(1 - p) × σ_x

A constant logit-space vol produces variable price-space vol: highest at p = 0.5, collapsing to zero near 0 and 1. The engine should be able to work in either space, but the model operates in logit space internally and converts to price space for display.

**Cumulative variance.** Given a volatility function σ(t, T_E) and an option expiry T_O, compute the cumulative logit-space variance over the option's remaining life:

    Σ² = integral from t to T_O of σ²(s, T_E) ds

For constant vol, this simplifies to Σ² = σ²_x × τ where τ = T_O - t.

All functions in this module must operate on both scalars and NumPy arrays (vectorized).

---

### 3.2 Core Pricer (`core/pricer.py`)

The heart of the engine. Computes European option prices using Gauss-Hermite quadrature on the logit-normal distribution.

**The pricing problem.** The logit price at option expiry T_O is normally distributed in logit space:

    x_TO | x_t ~ N(x_t, Σ²)

where x_t = logit(current price) and Σ² is the cumulative logit-space variance. The call price is:

    C(t) = exp(-rτ) × integral from -∞ to +∞ of max(sigmoid(x) - K, 0) × φ(x; x_t, Σ²) dx

where φ is the normal PDF and K is the strike. No closed-form exists because the sigmoid is nonlinear inside the max function.

**Gauss-Hermite quadrature.** Approximate the integral as a weighted sum using 64 nodes. The standard Gauss-Hermite rule integrates functions of the form f(z) × exp(-z²). Transform the pricing integral into this form by substituting x = x_t + Σ√2 × z, then evaluate:

    C ≈ exp(-rτ) × (1/√π) × Σ(i=1 to 64) w_i × max(sigmoid(x_t + Σ√2 × z_i) - K, 0)

where z_i and w_i are the standard Gauss-Hermite nodes and weights (available from NumPy/SciPy).

**Put pricing.** Either compute independently using the same quadrature with max(K - sigmoid(x), 0), or derive from put-call parity: P = C - p + K × exp(-rτ). The latter is faster and guarantees parity holds exactly.

**Required function signatures (conceptual — the agent decides exact API):**

- Price a single call given (p, K, T_O, Σ², r) → call_price
- Price a single put given (p, K, T_O, Σ², r) → put_price
- Price a full grid of options given (p, strikes[], expiries[], Σ²_matrix, r) → price_matrix
- The grid pricer must be vectorized — pricing 5 strikes × 3 tenors should not be 15 separate function calls.

**Inputs:**
- p: current underlying price, float in (0, 1)
- K: strike price, float in (0, 1)
- τ: time to option expiry in years (e.g., 14 days = 14/365)
- Σ²: cumulative logit-space variance (pre-computed by the vol estimator)
- r: risk-free rate (default 0.05 but nearly irrelevant for short-dated options)

**Outputs:**
- call_price: float in [0, 1-K]
- put_price: float in [0, K]
- Both should be in dollar terms (same units as the underlying contract price)

**Performance target:** < 2ms for a single (call, put) pair. < 10ms for a full grid of 5 strikes × 3 tenors with all Greeks.

---

### 3.3 Greeks (`core/greeks.py`)

All Greeks are computed via central finite differences with respect to price-space variables (what traders observe), not logit-space.

**Delta (Δ):** Sensitivity of option price to underlying price change.

    Δ = [C(p + dp) - C(p - dp)] / (2 × dp),  dp = 0.005

For calls: Δ ∈ [0, 1]. For puts: Δ ∈ [-1, 0]. Delta approaches its limits more gradually than Black-Scholes due to sigmoid compression.

**Gamma (Γ):** Rate of change of delta. Second derivative of option price with respect to underlying.

    Γ = [C(p + dp) - 2C(p) + C(p - dp)] / dp²

Gamma is highest for ATM options near expiry. In prediction markets, gamma can be extreme near resolution when p ≈ 0.5. This is the single most dangerous risk metric for a market maker.

**Vega (V):** Sensitivity to logit-space volatility.

    V = [C(σ_x + dσ) - C(σ_x)] / dσ,  dσ = 0.01

Largest for ATM options when cumulative variance is moderate. Near resolution, vega for ATM options spikes.

**Theta (Θ):** Time decay. Sensitivity to passage of time.

    Θ = -[C(τ) - C(τ - dτ)] / dτ,  dτ = 1/365

CRITICAL: Unlike equity options where theta is nearly always negative, prediction market options can have POSITIVE theta. This occurs when a known catalyst falls within the option's remaining life — as the catalyst approaches, expected future volatility increases faster than time decay erodes value. The engine MUST:
- Compute theta correctly (don't assume it's negative)
- Flag when theta is positive in the output
- Include a `theta_inverted: bool` field in the Greeks result

**Rho (ρ):** Sensitivity to risk-free rate. Negligible for short-dated PM options. Compute it but don't prioritize accuracy. Can be safely set to approximately zero for options with < 90 days to expiry.

**Implementation notes:**
- The bump sizes (dp = 0.005, dσ = 0.01, dτ = 1/365) are calibrated from the research. Don't change them without validating against the test suite.
- When bumping p, respect boundaries: if p + dp > 0.999 or p - dp < 0.001, use a one-sided difference.
- Greeks should be computed for the full option chain in a single vectorized pass, not option-by-option.

---

### 3.4 Volatility Estimation (`core/volatility.py`)

This module estimates the logit-space volatility that feeds into the pricer. Volatility estimation is the single most important determinant of pricing accuracy — a 10% vol error produces a ~10% price error, and wing options are even more sensitive (OTM options can be mispriced by 3× if the smile is ignored).

**Total volatility decomposition.** The instantaneous variance in logit space decomposes into three additive components:

    σ²(t, T_E) = σ²_base(t) + Σ_i σ²_Ei × k(t_Ei - t) + σ²_terminal(t, T_E)

1. **Base volatility (σ²_base).** Rolling historical estimate from logit-space returns. Use Exponentially Weighted Moving Average (EWMA):

        σ̂²_x,t = (1 - λ) × (Δx_t)² + λ × σ̂²_x,t-1

    where Δx_t = logit(p_t) - logit(p_t-1) and λ = exp(-ln2 / h) for half-life h days.

    Default half-life: 5 days (configurable). This balances responsiveness to regime changes against smoothness. The research tested 3-day and 7-day half-lives — shorter is more responsive but noisier.

    Requires at least 30 days of historical logit-return data for a stable initial estimate.

2. **Event volatility (σ²_Ei).** Scheduled catalysts (FOMC meetings, CPI releases, court rulings) create predictable spikes in expected volatility. For each event i:

        contribution_i = σ²_Ei × k(t_Ei - t)

    where k(τ) = exp(-τ² / (2h²)) is a Gaussian kernel with bandwidth h ≈ 1–2 days. This concentrates the vol spike around the event time and decays rapidly before and after.

    σ²_Ei (the magnitude of each event's vol impact) must be calibrated from historical data or set manually. Start with manual estimates based on event type:
    - FOMC rate decisions: high impact (σ_E ≈ 0.3–0.5 in logit space)
    - CPI data releases: medium impact (σ_E ≈ 0.2–0.4)
    - GDP releases: medium impact (σ_E ≈ 0.2–0.3)
    - Political debates/hearings: variable, high uncertainty (σ_E ≈ 0.3–0.6)

    These are rough starting points. Calibrate from actual market reactions as data accumulates.

3. **Terminal volatility (σ²_terminal).** As the underlying approaches resolution (T_E), the standard model breaks down. Within approximately 7 days of resolution, the price distribution becomes bimodal (concentrating near 0 and 1) rather than logit-normal. The terminal vol component adjusts for this.

    For the MVP, handle this via a regime switch rather than a continuous adjustment — see the Terminal module (3.6). The vol estimator should detect when T_E - t < 7 days and flag it so the pricer knows to switch models.

**Cumulative variance computation.** Given the three components above, compute the total cumulative logit-space variance over an option's life:

    Σ²(t, T_O) = integral from t to T_O of σ²(s, T_E) ds

For the base component with constant vol, this is just σ²_base × τ. For the event component, the Gaussian kernel integrates analytically (it's a scaled error function). For the MVP, numerical integration (trapezoidal rule with daily steps) is fine — the precision requirement is ~1% relative error, not machine precision.

**The critical insight for the event calendar.** An option that expires AFTER a catalyst should have higher implied vol than one expiring BEFORE it (even if the pre-catalyst option has a longer tenor). This non-monotonic vol term structure is the most distinctive feature of prediction market options and is what enables theta inversion. The cumulative variance calculation must correctly capture this by integrating through the event's vol spike only when the event falls within [t, T_O].

---

### 3.5 Volatility Surface (`core/vol_surface.py`)

In practice, implied volatility varies by strike (the "smile") and tenor (the "term structure"). This module parameterizes the surface.

**Strike dimension (smile).** At p = 0.5, expect a roughly symmetric smile. As p moves toward a boundary (e.g., p = 0.85), expect skew — higher implied vol for OTM puts than OTM calls, because the downside move to p = 0.5 is larger in logit space than the upside move to p = 0.95.

Use an adapted SABR (Stochastic Alpha Beta Rho) model in logit space. The research calibrated this and found it fits well:
- α (ATM vol level): derived from the EWMA base vol estimate
- ρ (skew correlation): approximately 0 when p ≈ 0.5, nonzero when p is near boundaries
- ν (vol-of-vol): controls the curvature of the smile. Research found ν ≈ 1.05

For the MVP: implement a simplified version where the smile adjustment is a quadratic function of moneyness (K - p) in logit space, calibrated to the SABR parameters above. Full SABR implementation is a v2 enhancement.

**Tenor dimension.** Dominated by the event calendar, not by the square-root-of-time scaling used in equity options. An option expiring after a catalyst has higher vol than one expiring before it. The cumulative variance computation from the vol estimator already handles this correctly — the surface just needs to reflect it.

**Critical constraint:** The vol surface must be arbitrage-free. This means:
- No butterfly arbitrage: for three equally-spaced strikes K1 < K2 < K3, the middle strike's price must not exceed the linear interpolation of the wing prices.
- No calendar spread arbitrage: for two expiries T1 < T2 with no catalyst between them, the longer-dated option must be worth at least as much as the shorter-dated one.
- Calendar spread arbitrage CAN be violated if a catalyst falls between T1 and T2. This is a feature, not a bug.

For the MVP, validate these conditions on every surface update and widen the bid-ask spread on any contract where the surface is questionable.

---

### 3.6 Terminal Regime (`core/terminal.py`)

Within approximately 7 days of the underlying's resolution date T_E, the logit-normal model breaks down. The price distribution becomes bimodal — concentrated near 0 and 1 — rather than bell-shaped.

**Detection.** Use the bimodality coefficient as a heuristic:

    b = (γ² + 1) / (κ + 3)

where γ is skewness and κ is excess kurtosis of the simulated terminal distribution. Values b > 5/9 ≈ 0.556 indicate bimodality. In practice, switch models when T_E - T_O < 7 days AND the underlying's vol is high enough that the distribution is meaningfully bimodal.

The simpler heuristic for the MVP: switch when T_E - T_O < 7 days, period.

**Mixture model.** Replace the logit-normal distribution with:

    p_TO ≈ α × δ_1 + (1 - α) × δ_0 + ε

where α ≈ p_t (current implied probability), δ_0 and δ_1 are point masses at 0 and 1, and ε is a small residual Beta-distributed component capturing remaining uncertainty.

**Terminal call price:**

    C_terminal ≈ exp(-rτ) × α × (1 - K)

**Terminal put price:**

    P_terminal ≈ exp(-rτ) × (1 - α) × K

These are simple and fast. The key insight: in the terminal regime, the option is essentially a bet on the event outcome weighted by the in-the-money payoff. The fancy stochastic calculus collapses to a probability times a payoff.

**Product design implication:** The engine should flag options that fall in the terminal regime. In a real trading context, these options should have wider spreads (to compensate for model uncertainty), higher margin requirements for sellers, and potentially not be offered at all within the final 48 hours before resolution (when gamma is most extreme).

---

### 3.7 Jump-Diffusion Monte Carlo (`core/jump_diffusion.py`)

The base logit-normal model assumes continuous price evolution. In reality, prediction market prices gap on news — a contract can move from 0.40 to 0.85 in seconds following a court ruling. A jump component captures this.

**The model.** In logit space:

    dx_t = σ(t, T_E) dW_t + J_t dN_t

where N_t is a Poisson process with time-varying intensity λ(t) and J_t ~ N(μ_J, σ²_J) are jump sizes.

**Jump intensity decomposition:**

    λ(t) = λ_base + Σ_i λ_Ei × k(t_Ei - t)

λ_base captures unscheduled news (background jump risk, e.g., 0.5–2 jumps per month). λ_Ei captures scheduled catalysts (same kernel as the vol decomposition).

**Monte Carlo implementation.** For each simulation path:
1. Generate diffusion increments: Δx_diffusion = σ × √Δt × Z, where Z ~ N(0,1)
2. Generate jump count: n_jumps ~ Poisson(λ × Δt)
3. If n_jumps > 0, generate jump sizes: J_k ~ N(μ_J, σ²_J) for k = 1..n_jumps
4. Total increment: Δx = Δx_diffusion + Σ J_k
5. Map back to price space via sigmoid

Use at least 50,000 paths for production pricing (standard error < 0.001). Use antithetic variates for variance reduction (for each path with innovations Z, also simulate -Z and average).

**When to use jump-diffusion vs. base model.** The Gauss-Hermite quadrature (base model) is fast (~1ms) and should be the default. Jump-diffusion Monte Carlo is slower (~100-200ms) and should be used when:
- A significant catalyst falls within the option's remaining life
- The option is OTM and jump risk materially affects its value
- For risk management and stress testing

In the MVP, compute the base model price for display and use jump-diffusion for risk management calculations in the background.

---

### 3.8 Validation (`core/validation.py`)

Every pricing run must pass a battery of no-arbitrage checks. Any violation indicates a bug or model inconsistency and should halt quoting on the affected contract.

**Put-call parity.** For every (p, K, τ, σ) combination:

    |C - P - (p - K × exp(-rτ))| < 0.001

This is the single most important check. If put-call parity fails, something is fundamentally wrong.

**Boundary conditions:**
- As p → 0: C → 0 smoothly, P → K × exp(-rτ) smoothly
- As p → 1: C → (1-K) × exp(-rτ) smoothly, P → 0 smoothly
- As τ → 0: C → max(p - K, 0), P → max(K - p, 0)
- As σ_x → 0: option values converge to intrinsic value
- As σ_x → ∞: call value → p × exp(-rτ)

**Monotonicity conditions:**
- Call value is non-decreasing in p (positive delta)
- Call value is non-increasing in K (higher strike = less valuable)
- Call value is non-decreasing in σ_x (higher vol = more valuable)

**Spread arbitrage conditions:**
- Vertical spread: C(K1) ≥ C(K2) for K1 < K2
- Butterfly: C(K1) - 2C(K2) + C(K3) ≥ 0 for equally-spaced K1 < K2 < K3
- Calendar spread: C(T1) ≤ C(T2) for T1 < T2, PROVIDED no catalyst falls between T1 and T2. If a catalyst does fall between them, this condition can legitimately be violated.

**Value bounds:**
- 0 ≤ C ≤ min(p, (1-K) × exp(-rτ))
- 0 ≤ P ≤ min(1-p, K × exp(-rτ))

The validation module should expose a function that takes a full option chain output and returns a validation report: pass/fail, which checks failed, by how much, and on which (strike, expiry) combinations.

---

### 3.9 Data Models (`models/`)

These define the data structures that flow through the system. Use Python dataclasses or Pydantic models.

**Contract.** Represents an underlying prediction market contract:
- ticker: string (e.g., "KXFEDDECISION-26MAR19")
- series_ticker: string (e.g., "KXFEDDECISION")
- title: string (human-readable, e.g., "Fed decision in March?")
- current_price: float (0, 1) — the "yes" price
- bid: float
- ask: float
- volume_24h: float
- open_interest: float
- resolution_date: datetime (T_E)
- status: enum (open, closed, settled)
- category: string (economics, politics, etc.)

**Option.** Represents a single option contract:
- underlying: reference to Contract
- option_type: enum (call, put)
- strike: float (0, 1)
- expiry: datetime (T_O, must be < T_E)
- lifecycle_phase: enum (early, catalyst, terminal) — auto-determined based on T_E - T_O

**PricingResult.** The complete output of pricing a single option:
- option: reference to Option
- price: float
- bid: float (price minus half-spread)
- ask: float (price plus half-spread)
- greeks: GreeksResult
- model_used: enum (logit_normal, jump_diffusion, terminal_mixture)
- cumulative_variance: float (Σ²)
- implied_vol: float (σ_x that would produce this price)
- pricing_timestamp: datetime
- validation_passed: bool

**GreeksResult:**
- delta: float
- gamma: float
- vega: float
- theta: float
- rho: float
- theta_inverted: bool (True if theta > 0)

**OptionChain.** The full set of options for one underlying:
- underlying: Contract
- expiries: list of datetimes
- strikes: list of floats
- calls: 2D array of PricingResult [expiry × strike]
- puts: 2D array of PricingResult [expiry × strike]
- vol_surface: VolSurface (implied vols across the grid)
- events_in_range: list of CatalystEvent
- generated_at: datetime

**CatalystEvent.** A scheduled event that affects volatility:
- name: string (e.g., "FOMC March Meeting")
- event_time: datetime
- category: string
- expected_vol_impact: float (σ_E in logit space)
- kernel_bandwidth: float (h in days, default 1.5)

---

### 3.10 Kalshi Data Client (`data/kalshi_client.py`)

Pulls live and historical data from the Kalshi API. The public endpoints require no authentication.

**Base URL:** `https://api.elections.kalshi.com/trade-api/v2` (covers ALL markets, not just elections despite the subdomain name)

**Key endpoints:**
- `GET /markets` — list markets, filterable by series_ticker, status, timestamps. Paginated (cursor-based, max 1000 per page). Returns: ticker, title, prices (yes_bid_dollars, yes_ask_dollars, last_price_dollars), volume, open_interest, close_time, expiration_time, status.
- `GET /markets/{ticker}` — single market details.
- `GET /markets/{ticker}/orderbook` — current order book. Note: only returns bids because of the reciprocal YES/NO relationship in binary markets.
- `GET /markets/trades` — trade history, filterable by ticker. Each trade has: ticker, yes_price_dollars, no_price_dollars, count, taker_side, created_time.
- `GET /series/{series_ticker}` — series metadata.

**Data normalization.** The client should normalize Kalshi's response format into the engine's Contract model. Key transformations:
- Convert yes_bid_dollars / yes_ask_dollars to floats in (0, 1)
- Map close_time / expiration_time to Python datetimes
- Compute mid_price as (bid + ask) / 2

**Polling strategy for MVP:** Poll the markets endpoint every 15 seconds for the tracked contracts. Store the time series of mid-prices in memory (and periodically flush to disk) for the vol estimator. For v2, upgrade to WebSocket for sub-second updates.

**Rate limiting:** Kalshi has API rate limits (varies by tier). The client must implement backoff and respect rate limit headers. For public endpoints, expect ~10 requests/second as a safe limit.

---

### 3.11 Event Calendar (`data/event_calendar.py`)

Maintains the list of upcoming catalysts that affect volatility for each contract.

**For MVP, this is manually maintained** in `config/events.yaml`. The format should be:

```yaml
events:
  - name: "FOMC March Meeting"
    time: "2026-03-19T14:00:00-04:00"
    affects_series:
      - KXFEDDECISION
    vol_impact: 0.4
    bandwidth_days: 1.5

  - name: "March CPI Release"
    time: "2026-04-10T08:30:00-04:00"
    affects_series:
      - KXCPI
    vol_impact: 0.3
    bandwidth_days: 1.0
```

The event calendar module reads this config, determines which events are relevant for a given contract and option expiry, and passes the event parameters to the vol estimator.

**Future enhancement:** Auto-detect events from news APIs or economic calendars. For now, manual entry is fine — there are only ~8 FOMC meetings and 12 CPI releases per year.

---

### 3.12 Option Chain Generator (in `engine.py`)

The orchestrator logic that ties everything together. Given an underlying contract ticker, it:

1. **Fetches current market data** from the Kalshi client.
2. **Retrieves historical prices** and computes EWMA base volatility.
3. **Loads the event calendar** and identifies relevant catalysts.
4. **Generates the strike grid.** For the dashboard/paper trading: every $0.05 from $0.10 to $0.90 (17 strikes). For real trading: the standardized grid {0.20, 0.35, 0.50, 0.65, 0.80} (5 strikes). If the current price is near a grid boundary, shift the grid to keep it centered.
5. **Generates the expiry schedule.** Based on time to resolution:
   - T_E > 6 months: monthly (3rd Friday)
   - 1–6 months: weekly (Fridays)
   - 1–4 weeks: Mon / Wed / Fri
   - < 1 week: daily at market close
   - Always enforce T_O < T_E with a safety buffer δ of at least 24 hours.
6. **Computes cumulative variance** for each (strike, expiry) combination, incorporating base vol, event vol, and terminal vol.
7. **Determines the pricing model** for each option: logit-normal (default) or terminal mixture (if T_E - T_O < 7 days).
8. **Runs the pricer** across the full grid.
9. **Computes Greeks** for the full grid.
10. **Runs validation** on the full chain output.
11. **Adds bid/ask spread** around the theoretical price. The spread is a function of:
    - Base spread: $0.02 per side for ATM, wider for OTM
    - Vol uncertainty: wider spread when vol estimate has higher uncertainty
    - Lifecycle phase: wider in terminal regime
    - Liquidity: wider when the underlying has wider spreads
12. **Returns the complete OptionChain** object.

**Refresh logic.** The engine should recompute the chain when:
- The underlying price moves by more than $0.005 (configurable)
- More than 30 seconds have elapsed since the last computation
- A new event enters the relevant window (e.g., an FOMC meeting is now within 7 days)
- Whichever trigger fires first.

---

## 4. Data Flow

```
Kalshi API  ──poll──>  kalshi_client  ──normalize──>  Contract model
                                                          │
                              event_calendar  ─────────>  │
                                                          │
                              history (stored prices) ──> volatility estimator
                                                          │
                                                          v
                                                     engine.py (orchestrator)
                                                          │
                              ┌────────────────┬──────────┼────────────┐
                              v                v          v            v
                          pricer         greeks      validation    vol_surface
                              │                │          │            │
                              v                v          v            v
                         OptionChain (complete output)
                              │
                    ┌─────────┼─────────┐
                    v         v         v
                 API       CLI       Notebook
               server    scripts   (research)
```

---

## 5. Validation & Testing Requirements

### Unit Tests (per module)

**test_transforms.py:**
- Logit/sigmoid are exact inverses for all p ∈ (0.01, 0.99) at 0.01 increments
- Jacobian p(1-p) matches numerical derivative of sigmoid
- Edge cases: p very close to 0 and 1 (1e-10, 1 - 1e-10)
- Vectorized operations produce same results as scalar

**test_pricer.py:**
- Put-call parity holds across 400+ (p, K, σ, τ) combinations (tolerance < 0.001)
- Prices match Monte Carlo reference values within 2 standard errors
- Boundary conditions: p → 0, p → 1, τ → 0, σ → 0, σ → large
- Known test case from the research: p=0.50, K=0.65, σ_x=0.80, τ=30/365 → call ≈ 0.034 (the Monte Carlo convergence table gives this reference)

**test_greeks.py:**
- Delta is positive for calls, negative for puts
- Gamma is positive for all options
- Put-call delta relationship: Δ_call - Δ_put = 1 (approximately)
- Theta inversion: construct a scenario with a catalyst at t + 5 days, verify theta > 0 for an ATM option expiring at t + 10 days

**test_validation.py:**
- All no-arbitrage conditions pass for a "normal" option chain
- Deliberately introduce violations and verify detection: wrong call price (break parity), non-monotonic in strike, negative butterfly

**test_volatility.py:**
- EWMA converges to true vol for simulated constant-vol logit-normal paths
- Event calendar correctly adds vol spikes around catalyst dates
- Cumulative variance over a window containing an event is higher than over an equal window without one

### Integration Tests

**test_integration.py:**
- End-to-end: given a contract ticker, generate a complete option chain, verify all validation checks pass
- With mock Kalshi data: verify the full pipeline from raw API response through to OptionChain output

### Regression Tests

Once the engine is producing correct results, snapshot a set of (input, output) pairs and add regression tests to catch any future changes that break pricing.

---

## 6. Performance Requirements

| Operation | Target | Notes |
|-----------|--------|-------|
| Single (call, put) pricing | < 2ms | Gauss-Hermite, 64 nodes |
| Full option chain (5 strikes × 3 tenors, all Greeks) | < 10ms | Vectorized |
| Full dashboard chain (17 strikes × 4 tenors, all Greeks) | < 50ms | For display |
| Monte Carlo pricing (50K paths) | < 200ms | Jump-diffusion |
| Validation suite on full chain | < 5ms | All no-arbitrage checks |
| Vol estimation update | < 1ms | EWMA is O(1) per update |

The engine must be fast enough to reprice the full option chain every time the underlying moves by $0.005, which could be every few seconds during active markets. The bottleneck will be the Kalshi API polling rate, not the engine.

---

## 7. Configuration & Constants

All tunable parameters should be in `config/pricing.yaml`, not hardcoded.

```yaml
pricing:
  quadrature_nodes: 64
  monte_carlo_paths: 50000
  risk_free_rate: 0.05

volatility:
  ewma_halflife_days: 5
  min_history_days: 30
  event_kernel_bandwidth_days: 1.5

greeks:
  dp_bump: 0.005
  dsigma_bump: 0.01
  dt_bump_days: 1  # 1/365 years

option_chain:
  dashboard_strikes: [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]
  trading_strikes: [0.20, 0.35, 0.50, 0.65, 0.80]
  safety_buffer_hours: 24  # T_O must be at least this many hours before T_E
  reprice_threshold: 0.005  # Reprice when underlying moves by this much
  reprice_interval_seconds: 30  # Max time between reprices
  terminal_regime_days: 7  # Switch to mixture model when T_E - T_O < this

spreads:
  base_half_spread: 0.01  # $0.01 per side for ATM
  otm_multiplier: 1.5     # OTM options get wider spreads
  terminal_multiplier: 2.0 # Terminal regime gets wider spreads
  min_spread: 0.005       # Never quote tighter than this
  max_spread: 0.10        # Never quote wider than this

validation:
  parity_tolerance: 0.001
  monotonicity_tolerance: 0.0001
  butterfly_tolerance: -0.0001  # Allow tiny negative due to numerics
```

---

## 8. Build Order & Milestones

Build in this order. Each milestone should be independently testable.

### Milestone 1: Pure Math (no I/O)
- `core/transforms.py` + tests
- `core/pricer.py` + tests (hardcoded inputs, verify against research paper values)
- `core/greeks.py` + tests
- `core/validation.py` + tests
- Deliverable: a Python module that can price any option given (p, K, τ, σ, r) and produce validated Greeks.

### Milestone 2: Volatility
- `core/volatility.py` + tests (using synthetic price series)
- `data/event_calendar.py` + config
- `core/vol_surface.py` (simplified — flat smile + event adjustment for MVP)
- Deliverable: given a historical price series and event calendar, produce a volatility estimate and cumulative variance for any option expiry.

### Milestone 3: Kalshi Integration
- `data/kalshi_client.py` + tests (with mock responses)
- `data/history.py` (store and retrieve historical prices)
- `models/` (all data models)
- Deliverable: pull live prices from Kalshi, store history, normalize into engine models.

### Milestone 4: Orchestration
- `engine.py` (ties everything together)
- `scripts/generate_chain.py` (CLI tool: "give me the option chain for KXFEDDECISION")
- Full integration tests
- Deliverable: run a single command and get a complete, validated option chain for a live Kalshi contract.

### Milestone 5: Terminal & Jump-Diffusion
- `core/terminal.py` + tests
- `core/jump_diffusion.py` + tests
- Integrate into engine.py (model selection logic)
- Deliverable: correct pricing across all lifecycle phases.

### Milestone 6: Risk Layer
- `risk/portfolio.py`
- `risk/margin.py`
- `risk/limits.py`
- `risk/pnl.py`
- Deliverable: track a paper portfolio, compute aggregate Greeks, enforce limits.

### Milestone 7: API Server
- `api/` (FastAPI routes)
- WebSocket for real-time price streaming
- Deliverable: a running server that the frontend can consume.

---

## 9. Future Layers (Out of Scope for Now)

These are documented for context but should NOT be built until Milestones 1–7 are complete.

**Frontend (packages/web/).** React/TypeScript SPA. Option chain display, payoff diagrams, vol surface visualization, paper trading UI. The three differentiating features:
1. Probability-framed view (toggle between price and probability)
2. Bounded payoff visualizer (show the [0,1] walls)
3. Theta inversion highlighting (flag positive theta with visual indicator)

**Real Trading.** When transitioning from paper to real money:
- Settlement engine (TWAP with trimmed mean)
- Hedging infrastructure (automated Kalshi trading for delta management)
- KYC/AML integration
- Customer fund segregation

**Correlation Engine.** Multi-contract portfolio risk. EWMA correlation estimation in logit space with shrinkage regularization. Essential when offering options on related contracts (e.g., both "GOP wins Senate" and "GOP wins Presidency").

---

## Appendix: Key Reference Values for Testing

From the comprehensive research report, use these as ground-truth test cases:

| Test Case | p | K | σ_x | τ (days) | Expected Call Price |
|-----------|---|---|-----|----------|-------------------|
| OTM Call (MC convergence) | 0.50 | 0.65 | 0.80 | 30 | ~0.034 |
| ATM (pricing engine bench) | 0.50 | 0.50 | 1.0 | 14 | ~0.200 |

Pricing engine latency benchmark: 5 strikes × 3 tenors with full Greeks should complete in < 10ms (research achieved 1.3ms mean, 1.6ms p99).

Put-call parity: tested across 400+ combinations with zero violations at 0.001 tolerance.

SABR calibration reference (p=0.50, τ=14 days): α=1.611, ρ=0.000, ν=1.050, MSE=0.0206.

Vol sensitivity: a 10% error in σ_x produces approximately a 10% error in ATM option price (near-linear relationship).