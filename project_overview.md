# Meridian — Project Overview

**The first options platform for prediction markets.**

**Project Name:** Meridian

---

## What This Is

Meridian is a platform that lets traders buy and sell options — calls and puts — on prediction market contracts. The underlying assets are binary event contracts traded on platforms like Kalshi and Polymarket, where a contract price p ∈ (0, 1) represents the market's implied probability of a real-world event occurring (e.g., "Will the Fed cut rates in June?" trading at $0.45 = 45% implied probability).

We write European-style options on these contracts. A call option with strike K = $0.50 expiring in two weeks pays max(p_TO - K, 0) at expiry. A put pays max(K - p_TO, 0). These options give traders leveraged directional exposure, hedging capability, volatility trading, and event-specific speculation — tools that exist in every mature financial market but do not yet exist for prediction markets.

As of March 2026, no one offers this product. We are building the entire stack: the pricing model, the trading infrastructure, and the market itself.

---

## Why This Matters

Prediction markets are at an inflection point. Kalshi posted $43B in notional volume in 2025. Polymarket's growth has been even more aggressive internationally. The Federal Reserve published research validating Kalshi's macro markets as forecasting tools on par with professional surveys and financial derivatives. Robinhood, Interactive Brokers, and CME Group have all entered or are entering the space. The total industry hit $40B in annual volume in 2025, up nearly 400% from the prior year.

Yet the derivative infrastructure surrounding prediction markets remains primitive compared to traditional financial markets. There are no options. No volatility products. No structured products. No portfolio margining. The infrastructure gap is enormous — and closing it is what creates the next layer of value in the prediction market ecosystem.

Options are the most natural first derivative. They exist because market participants want to express conditional views on price movements without taking full directional risk. In prediction markets, this need is acute:

- **Leveraged bets.** A trader who thinks a $0.45 contract will rise to $0.70 can buy a call for a fraction of the contract's price, getting leveraged upside with capped downside.
- **Hedging.** A trader with a large long position in a Kalshi contract can buy puts as insurance.
- **Yield generation.** Contract holders can sell covered calls to earn premium income.
- **Volatility trading.** Options let traders bet on how much a contract will move, not just which direction — a dimension currently inaccessible.
- **Event speculation.** Options spanning a known catalyst (FOMC meeting, CPI release, debate) let traders speculate on the magnitude of the market reaction without guessing direction.

None of this is possible today. We make it possible.

---

## The Research Foundation

The platform is built on original research that solves the fundamental theoretical problem: how do you price options on an asset that is bounded to (0, 1), has a finite lifespan, exhibits bimodal terminal distributions, and is driven by discrete event catalysts rather than continuous earnings flows?

Standard option pricing theory (Black-Scholes and its extensions) assumes unbounded prices, continuous trading, and log-normal distributions. None of these hold for prediction markets. Our research develops a from-scratch framework that addresses every structural difference.

### The Logit-Normal Diffusion Model

The central innovation. The logit transform maps bounded prices p ∈ (0, 1) to unbounded logit space x ∈ (-∞, +∞):

    x = ln(p / (1 - p))

In logit space, standard stochastic calculus applies. We model the logit price as a driftless Brownian motion under the risk-neutral measure, which automatically respects price boundaries when mapped back to probability space via the sigmoid function. This is analogous to how log-returns are used in equity option pricing, but adapted for bounded domains.

The resulting pricing integral has no closed-form solution (because the sigmoid is nonlinear inside the max function), but is efficiently computed via Gauss-Hermite quadrature with 64 nodes in approximately 1 millisecond per evaluation.

### Jump-Diffusion Extension

Prediction market prices gap on news. A contract can move from $0.40 to $0.85 in seconds following a court ruling or election call. Pure diffusion cannot capture this. We augment the base model with a compound Poisson jump process in logit space, where jump intensity is time-varying and decomposes into background risk (unscheduled news) plus scheduled catalyst risk (FOMC meetings, data releases, rulings). Priced via Monte Carlo simulation with 50,000+ paths.

### Volatility Decomposition

Total volatility decomposes into three components: base volatility (estimated via EWMA on historical logit-returns), event-driven volatility (Gaussian kernel spikes around scheduled catalysts), and terminal volatility (adjustment as the underlying approaches resolution). This decomposition produces a non-monotonic vol term structure driven by the event calendar — fundamentally different from equity options where longer tenor generally means higher vol.

### Terminal Regime Handling

Within approximately 7 days of the underlying's resolution date, the logit-normal model breaks down. The price distribution becomes bimodal (concentrated near 0 and 1) rather than bell-shaped. The research develops a mixture model that handles this regime: the terminal price is approximated as a probability-weighted combination of point masses at 0 and 1 with a residual Beta component. The engine automatically detects the terminal regime and switches models.

### Volatility Surface

Implied volatility varies by strike (the "smile") and tenor (the "term structure"). We adapt the SABR (Stochastic Alpha Beta Rho) model for logit-space dynamics. The logit transform naturally symmetrizes the smile around p = 0.5, with skew emerging as the underlying moves toward boundaries.

### Validated Results

The research program produced validated, quantitative results across eight workstreams:

- **Pricing accuracy:** Put-call parity validated across 400+ parameter combinations with zero violations at $0.001 tolerance.
- **Performance:** Full option chain (5 strikes × 3 tenors with all Greeks) priced in 1.3ms mean latency.
- **Terminal regime:** Bimodality coefficient analysis determines when model switching is necessary. Minimum option tenors calibrated by underlying price and volatility.
- **Vol sensitivity:** 10% vol error → ~10% ATM price error. OTM wing options mispriced by up to 3× when the smile is ignored — accurate smile modeling is essential.
- **Settlement design:** 30-minute trimmed TWAP costs >$500 to distort by $0.05, making manipulation economically irrational in liquid markets.
- **Market microstructure:** Full order book simulation with market-making agent. Naïve market making is unprofitable; profitable operation requires accurate vol estimation, dynamic spreads, and disciplined risk limits.
- **Correlation:** Ignoring correlation between related contracts understates tail risk by 29%. EWMA correlation tracking is necessary but insufficient during regime shifts — stress overlays are essential.
- **Risk management:** 1,000-day stress simulation with zero risk limit breaches under calibrated limits. 99% VaR of -$40.32 is well within the $5,000 daily loss limit.

---

## The Product

### Version B: "You Are the House"

The platform operates as the sole market maker. Every option trade is between the user and our platform. We quote bids and offers using our pricing engine, manage risk through delta-hedging in the underlying prediction market, and profit from the bid-ask spread plus any systematic edge from superior volatility estimation.

This eliminates the chicken-and-egg liquidity problem that kills most new options markets. Every user who arrives can trade immediately. We don't need external market makers before we have volume, and we don't need volume before we have market makers. The pricing model is the product.

Bounded payoffs cap our risk: the maximum loss on any short call is (1 - K), and on any short put is K. Unlike equity options where naked call selling has theoretically unlimited loss, prediction market options have finite, calculable worst cases. This makes the market-making operation fundamentally less capital-intensive than its equity equivalent.

The transition to a full exchange (Version C) happens naturally once flow justifies inviting third-party market makers to compete with us.

### Platform Components

**1. Pricing Engine (the core asset)**

The logit-normal diffusion model with jump-diffusion extension, EWMA volatility estimation, event-calendar integration, SABR-adapted vol surface, terminal regime handling, and a comprehensive no-arbitrage validation suite. This is the intellectual property of the platform — the thing no one else has built.

The engine continuously pulls live contract data from Kalshi, estimates volatility, and produces a full option chain (prices, Greeks, implied vols) for every tracked contract. It reprices whenever the underlying moves by more than $0.005 or every 30 seconds, whichever comes first.

**2. Option Chain Interface**

The primary user-facing experience. Resembles a traditional option chain (calls left, puts right, strikes in the center) but adapted for prediction markets:

- **Probability-framed view.** Toggle between standard price display and a probability framing where everything is expressed as "this option profits if the implied probability moves from X% to above Y%." Prediction market traders think in probabilities, not dollar prices. This toggle translates the abstract math into the language they already use.

- **Bounded payoff visualizer.** Interactive payoff diagram for any position or combination of positions, with the key structural difference from equity options highlighted: the underlying is bounded to [0, 1], so the payoff diagram has hard walls. A short call's maximum loss is visually obvious and finite. This is both educational and a selling point — it makes the bounded risk tangible.

- **Theta inversion highlighting.** When theta is positive (option value increases as time passes because an approaching catalyst raises expected volatility faster than time decay erodes value), the interface highlights this visually. This is one of the most counterintuitive and distinctive features of prediction market options. Traders who understand equity options will immediately notice something different, which creates engagement and conversation.

- **Event calendar overlay.** A visual timeline showing upcoming catalysts — FOMC meetings, CPI releases, court rulings, political events — integrated into the option chain. Users can see exactly which option expiries fall before vs. after each catalyst, and how the vol term structure reflects the event calendar. The insight that options expiring after a catalyst are priced at higher vol than those expiring before it — even if the pre-catalyst option is longer-dated — is immediately visible and unique to this product.

- **Lifecycle phase indicator.** Each option is tagged as early phase (>90 days to resolution, most equity-like behavior), catalyst phase (7-90 days, event-driven dynamics dominate), or terminal phase (<7 days, bimodal distribution, extreme gamma). The indicator helps traders understand which pricing regime applies and what risks are elevated.

- **Greeks display.** Delta, gamma, vega, theta for every option in the chain, with portfolio-level aggregation for multi-leg positions. The theta display specifically calls out the sign — positive theta is flagged so traders don't rely on the standard equity intuition that time decay always favors the option seller.

**3. Paper Trading Engine**

Before real money flows, users trade against the pricing engine's theoretical values. They submit orders, the engine fills them at the model's bid or ask, and their paper portfolio tracks P&L in real-time as underlying prices move.

Paper trading serves three purposes: it validates demand (which contracts attract option interest, what strikes and expiries people choose, how they size), it builds a qualified user pipeline (best paper traders become first real-money users), and it stress-tests the platform infrastructure.

The paper trading engine uses the same risk management infrastructure that will govern real trading: margin requirements (full collateralization for sellers), position limits, portfolio Greeks aggregation. Users learn the system's rules before money is at stake.

**4. Risk Management System**

The risk layer that governs both our market-making exposure and user position management.

- **Margin model.** Full collateralization for option sellers in v1. Short call sellers post (1 - K) per contract. Short put sellers post K per contract. Buyers pay full premium upfront. No credit risk, no margin calls, no default scenarios. Capital-inefficient but appropriate for a new platform building trust. Risk-based margining (SPAN-like) comes in v2 after 6+ months of trading data.

- **Position limits.** Calibrated to the underlying market's actual liquidity, not just notional exposure. Per-user limits: 500 contracts per option series, $50K notional per event category, $10K delta per contract. Market-wide limits: 5,000 contracts per option series. Limits are set so that the maximum option payoff from manipulation is always less than the cost of sustaining a manipulated price for the full settlement TWAP window.

- **Portfolio risk monitoring.** Real-time aggregation of portfolio delta (±$25K limit), gamma (±$5K per $0.01 move limit), vega (±$10K per 1% vol move limit), and concentration (≤30% single contract, ≤50% single event category). Auto-widen spreads at $3K daily loss, halt quoting at $5K.

- **Circuit breakers.** Halt options trading on a 15-cent underlying move in 5 minutes (L1, 5-minute halt). Halt and cancel all orders on a 30-cent move in 15 minutes (L2, 30-minute halt). Reject trades at prices more than 3× theoretical value.

- **Hedging infrastructure.** Automated delta management via the underlying prediction market. Discrete rebalancing at defined trigger points: every 15 minutes, or when underlying moves >$0.02, or when portfolio delta exceeds ±$2,000 notional — whichever fires first. Cross-hedging across correlated contracts where correlation estimates support it.

**5. Settlement System**

Cash settlement via Trimmed Time-Weighted Average Price (TWAP): sample the underlying's mid-quote every 10 seconds over a 30-minute window centered on option expiry, discard the top and bottom 10% of observations, settle at the trimmed mean. This makes manipulation expensive — sustaining an artificial price for 30 minutes requires continuous capital deployment. Research shows this costs >$500 per $0.05 of distortion for reasonably liquid markets.

Early resolution protocol: if the underlying event occurs before option expiry, all outstanding options are immediately exercised at the resolution price (0 or 1). Clean, unambiguous, no discretion.

**6. API**

RESTful and WebSocket APIs for programmatic access. The API serves the frontend, but also enables third-party algorithmic traders and, eventually, designated market makers. Key endpoints:

- Contract discovery and live prices
- Full option chain with prices and Greeks
- Volatility surface data
- Event calendar
- Paper trading (order submission, portfolio, P&L)
- Real-time price streaming via WebSocket

---

## Competitive Position

As of March 2026, no one offers options on prediction market contracts. The competitive landscape is empty. This is a greenfield opportunity with a first-mover advantage that is self-reinforcing: liquidity begets liquidity, and the platform that establishes liquidity first captures a disproportionate share of flow.

Potential future competitors and the moat against each:

- **Kalshi building options natively.** Mitigated by offering partnership first (cheaper and faster than building in-house). If they build anyway, pivot to infrastructure licensing.
- **DeFi protocols adapting to PM underlyings.** Mitigated by moving fast on crypto-settled options as a parallel track.
- **Traditional exchanges (Cboe, CME).** Long-term threat (2-3+ years away). First-mover advantage and specialized pricing model provide a window.
- **Other startups.** Mitigated by publishing the research paper to establish intellectual priority, executing fast, and building network effects through liquidity.

The defensible moat, long-term, rests on five pillars: liquidity network effects (the strongest moat in financial markets), a proprietary pricing model calibrated on real trading data (competitors starting later won't have this calibration), regulatory approvals (expensive and slow to replicate), established market-maker relationships (sticky once firms integrate), and brand as the "options authority" in prediction markets.

---

## Target Markets for v1

**Fed rate decisions** — the flagship. FOMC meetings are perfect catalysts with known dates, high volume, institutional attention, and the Federal Reserve's own validation of Kalshi's forecasting quality. The vol term structure around FOMC meetings will visually demonstrate the event calendar feature and theta inversion.

**CPI / Inflation** — monthly releases create regular catalyst events. Multiple strike levels (will inflation exceed 3%, 4%, etc.) create natural option demand.

**GDP and unemployment** — quarterly releases, longer-dated contracts good for demonstrating the full option lifecycle.

**2026 midterm elections** — long-dated, high open interest, multiple correlated contracts (House control, Senate control, individual races) that demonstrate correlation modeling and cross-hedging.

Expand to crypto price contracts, international events, and other categories after the engine is validated and the initial user base is established.

---

## Business Model

Revenue comes from three sources:

1. **Bid-ask spread.** Every option we quote has a spread — we buy at the bid and sell at the ask. At a $0.03-$0.05 spread on options with ~$0.08 average premium, we capture roughly 20-30% of the premium value per trade. Scales linearly with volume.

2. **Volatility edge.** By systematically quoting implied volatility slightly above our best estimate of realized volatility, we collect more premium on sold options than the expected payoff. If our vol model is better calibrated than the market's consensus (and it should be — we're the only ones with this calibration infrastructure for prediction markets), this is pure alpha.

3. **Data and analytics.** Implied volatility surfaces, historical Greeks, event impact data, and pricing tools sold as subscriptions. Retail: $29-$99/month. Institutional/API: $500-$2,000/month. This is a secondary revenue stream but it funds operations during the early low-volume period and builds the user base.

Unit economics at scale: at 100,000 contracts/day (the target for a standalone exchange), revenue from spread + exchange fees reaches approximately $876K/year. At 1,000,000 contracts/day, $8.76M/year. The market-making P&L from vol edge is additive and grows with volume.

---

## Phased Roadmap

### Phase 1: Establish Credibility (Months 1-3)

Publish the research paper on SSRN and arXiv. Launch the pricing dashboard — a free web tool showing theoretical option prices, implied vol, and Greeks for top Kalshi contracts. Begin content strategy (weekly analysis, Twitter/X threads on PM volatility and pricing anomalies). Engage Wharton faculty (Phil Tetlock's group, derivatives/microstructure faculty). Build the pricing engine and validate against live data.

Targets: 1,000+ paper reads, 500+ weekly dashboard users, 2+ faculty advisory relationships.

### Phase 2: Validate Demand (Months 3-6)

Launch paper trading. Users submit simulated orders against the pricing engine. Track which contracts attract interest, what strikes and expiries people choose, how frequently they trade. Build the waitlist for real trading. Approach 3-5 trading firms about market-making partnerships. Initiate conversations with Kalshi's business development team. Engage CFTC-specialized counsel.

Targets: 200+ active paper traders, 1,000+ waitlist signups, 1-2 DMM letters of intent.

### Phase 3: Launch Real Trading (Months 6-12)

Soft launch with top 50-100 paper traders. Start with 3-5 underlying contracts. Platform acts as primary market maker (Version B). Iterate rapidly on pricing, risk, and UX based on real trading data. Build out compliance infrastructure (KYC/AML, fund segregation, audit trail). Public launch by month 10-12.

Targets: 1,000+ daily option volume, 100+ monthly active traders, pricing model accuracy within 20% of realized vol.

### Phase 4: Scale (Months 12-24)

Expand to 20+ underlying contracts. Onboard 5+ third-party market makers, transitioning from principal trading to exchange model. Launch algorithmic trading API. Pursue regulatory registration (DCM or SEF) if volume justifies. Explore international expansion and crypto-settled options.

Targets: 50,000+ daily volume, 2,000+ monthly active traders, $500K-$1M ARR.

---

## Tech Stack Summary

- **Pricing Engine:** Python (NumPy, SciPy). Pure math in an isolated module with zero I/O dependencies. Gauss-Hermite quadrature for base model, Monte Carlo for jump-diffusion.
- **API Server:** Python (FastAPI). REST + WebSocket for real-time price streaming.
- **Frontend:** React / TypeScript. Option chain, payoff diagrams, vol surface visualization, paper trading UI.
- **Data:** Kalshi REST API (polling, upgrading to WebSocket). Historical data in local time-series storage. Event calendar in YAML config.
- **Infrastructure:** Monorepo. All config externalized to YAML. Docker for local dev.

---

## Key Risks

**Regulatory.** Options on event contracts occupy novel regulatory territory. The CFTC has jurisdiction but no explicit framework exists. Mitigated by pursuing partnership with Kalshi (leveraging their DCM status) as primary path, with offshore/crypto as parallel track.

**Model risk.** The pricing model may be miscalibrated, leading to systematic losses from market-making. Mitigated by bounded payoffs (capping worst-case losses), vol markup in quotes, backtesting against historical data, and running multiple models in parallel.

**Liquidity.** The underlying prediction markets may not have enough liquidity to support delta-hedging at scale. Mitigated by only offering options on contracts with >$500K daily volume and <$0.05 spreads, and by calibrating position limits to underlying liquidity.

**Competition.** Kalshi could build options natively, or a well-funded startup could enter. Mitigated by first-mover advantage, published research establishing intellectual priority, and the self-reinforcing nature of liquidity.

**Demand.** Prediction market traders may not want options. Mitigated by paper trading as a demand validation tool before committing capital to real trading.

---

*This document is a living reference. Update as the project evolves, decisions are made, and assumptions are validated or invalidated.*