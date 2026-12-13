# Build Prompts History

This document preserves the chronological prompts used to design and build the **Kite Algo Trading** dashboard with an AI coding assistant—from initial Kite Connect authentication through backtesting, live WebSocket breakout scanning, and confirmed GTT placement.

---

## Prompt 1 — React + Vite & FastAPI Kite Login + User Tab

> Build a React + Vite frontend with a Python FastAPI backend for Zerodha Kite Connect login.
> Create a login page with:
> - API Key
> - API Secret
> - Request Token
> - Login button
>
> On Login, send the values to FastAPI, use the Kite Connect SDK to generate the access token, save the token on the backend, and never show it in the browser.
> Reuse the saved access token during local development so the user does not need to log in again after every code change.
> Then navigate to a dashboard.
> The dashboard should have tabs.
> Create a User tab that calls the backend profile API and displays:
> - User Name
> - User ID
> - Products
> - Exchanges
>
> Use a clean dashboard design and create it in dark mode, while keeping the UI easy to customize.
> Keep the UI professional, beginner-friendly, and include setup/run instructions.

---

## Prompt 2 — Generate Kite Login URL Helper

> Add a button on the login page to generate the Kite login URL so the user can obtain a fresh one-time `request_token` directly from the frontend (using the entered API Key or `.env` `KITE_API_KEY` fallback, without exposing `KITE_API_SECRET` or `KITE_ACCESS_TOKEN`).

---

## Prompt 3 — Nifty 100 SMA Crossover Scanner (`Signals` Tab)

> Add a Signals tab to the existing Zerodha dashboard.
> Build a Nifty 100 SMA crossover scanner:
> - Load Nifty 100 symbols from the official Nifty Indices CSV
> - Map symbols to Kite NSE instrument tokens
> - Fetch daily historical candles
> - Calculate SMA 6 and SMA 30
> - Detect bullish and bearish crossovers
> - Rank stocks by the most recent crossover date first
>
> The Signals tab should include:
> - Short SMA input (default 6)
> - Long SMA input (default 30)
> - Lookback Days input
> - Max Stocks input
> - Generate Signals button
>
> Show results in a polished table with:
> `Rank`, `Ticker`, `Company`, `Crossover Type`, `Crossover Date`, `Close`, `SMA 6`, `SMA 30`.
> Keep the UI consistent, professional, and beginner-friendly.

---

## Prompt 4 — 1-Year Single-Stock Backtest Drawer

> Add a Backtest Drawer to the Signals tab so clicking any stock row runs an instant 1-year `SMA 6 / SMA 30` (or active SMA parameters) long-only `CNC` simulation on that stock with configurable simulation capital (default ₹5,000), showing net P&L after estimated Zerodha fees, win rate, max drawdown, an inline price + SMA chart with crossover markers, and a simulated trade log.

---

## Prompt 5 — High-Volume Breakout & Retest Scanner (`Algo Signals` Tab + Live Ticks)

> Add an Algo Signals tab to the existing dashboard.
> - Sidebar label: `Algo Signals`
> - Page title: `High-volume breakout and retest setups`
> - Data source: `GET /api/scanner-data`
>
> Use these exact scanner parameters:
> - Volume lookback: `20` candles
> - Volume multiplier: `3`
> - Price lookback: `20` candles
> - Maximum breakout age: `20` candles
> - Midpoint tolerance: `1%`
>
> Normalize candles (`YYYY-MM-DD`, numeric OHLCV, sorted oldest first), require at least `25` candles, scan backward from the second-last candle for green candles (`close > open`) with `volume >= 3 * avgVol` and `close > prevHigh` where a subsequent candle exceeded `breakoutHigh` (`maxPriceAfter > breakoutHigh`), `|distanceFromMidpoint| <= 1%`, and `daysSince <= 20`. Sort by lowest `daysSince` then lowest `|distanceFromMidpoint|`.
>
> Support live prices via `/ws/ticks?tokens=...&mode=full` (subscribing only to triggered symbols) with an OHLC snapshot (`GET /api/ohlc`) fallback and latest candle close fallback, keeping scanner ranking fixed until re-run.

---

## Prompt 6 — Confirmed Live GTT Placement Workflow (`GTT Placement` Tab)

> Add the GTT Placement workflow with explicit user confirmation before placing real single-leg `CNC` BUY GTT orders on Zerodha Kite via `kite.place_gtt(trigger_type=kite.GTT_TYPE_SINGLE, ...)`:
> - Add a read-only **GTT Placement** tab (`GTT Order Placement` / `Kite GTT Placement` table) derived from current **Algo Signals** results, sharing the same live WebSocket tick state.
> - Add one **Run Live** button on **Algo Signals** that refreshes scanner data, reruns the scanner, merges OHLC + WebSocket LTP, calls `POST /api/algo-orders/gtt-state`, displays an explicit confirmation modal for `ready` rows, and only calls `POST /api/algo-orders/live-gtt` (`confirm_live: true`) after user confirmation.
> - Enforce `Decimal` tick-size rounding from `kite.instruments("NSE")`, `5%` planned stoploss (`planned_after_buy`, never placing a sell GTT before buy execution), per-symbol locking, and duplicate-order prevention against `kite.get_gtts()`, `kite.orders()`, `kite.positions()`, and `kite.holdings()`.
> - Verify all behavior using mocked Kite clients in automated tests—never place real broker orders during tests.
