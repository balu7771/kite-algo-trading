# AI Assistant Instructions (`kite-algo-trading`)

Use these instructions whenever modifying, extending, or reviewing this repository.

---

## 1. Architecture Overview

- **Backend (`backend/`)** — Python 3.11 + FastAPI + `kiteconnect`:
  - `backend/main.py`: REST & WebSocket API routes (`/api/auth/*`, `/api/profile`, `/api/signals/*`, `/api/scanner-data`, `/api/ohlc`, `/ws/ticks`, `/api/algo-orders/*`).
  - `backend/token_store.py`: Persists `api_key` and `access_token` server-side in `backend/.kite_session.json` (gitignored) and syncs `KITE_ACCESS_TOKEN` in `.env`.
  - `backend/kite_service.py`: Thin wrapper around `KiteConnect` for auth and profile retrieval.
  - `backend/scanner_service.py`: Nifty 100 CSV loader (`ind_nifty100list.csv`), NSE instrument mapper, and SMA crossover scanner.
  - `backend/scanner_cache_service.py`: Disk-cached Nifty 100 daily candles (`backend/.scanner_cache.json`, gitignored) and `kite.ohlc` snapshot helper.
  - `backend/backtest_service.py`: 1-year `CNC` long-only SMA crossover backtester with estimated statutory + DP charges.
  - `backend/gtt_service.py`: Read-only Kite state checker (`get_gtts`, `orders`, `positions`, `holdings`), `Decimal` tick-size rounding, per-symbol locking, and confirmed single-leg `CNC` BUY GTT placement (`kite.place_gtt`).
- **Frontend (`frontend/`)** — React 18 + Vite:
  - `frontend/vite.config.js`: Proxies `/api` to `http://127.0.0.1:8000` and `/ws` (`ws: true`) to `ws://127.0.0.1:8000`.
  - `frontend/src/hooks/useAlgoGttWorkflow.js`: Shared state for **Algo Signals**, **GTT Placement**, OHLC snapshot fallback, and the single shared `/ws/ticks` WebSocket connection.
  - `frontend/src/utils/breakoutRetestScanner.js`: Breakout & midpoint-retest scanner logic + unit tests in `breakoutRetestScanner.test.mjs`.
  - `frontend/src/styles/theme.css`: CSS custom properties for dark-mode theme customization.

---

## 2. Non-Negotiable Security & Trading Safety Rules

1. **Never expose secrets to the browser:**
   - Never return `access_token` or `api_secret` in any HTTP response, WebSocket frame, log, or frontend state.
   - Never commit `.env`, `backend/.kite_session.json`, or `backend/.scanner_cache.json`.
   - Never hardcode real API keys, secrets, client IDs, names, or emails in source files, placeholders, or tests.
2. **Never place real broker orders silently or in tests:**
   - `POST /api/algo-orders/gtt-state` must stay strictly read-only.
   - `POST /api/algo-orders/live-gtt` must require `confirm_live === True` (returning HTTP `400` otherwise) and repeat all Kite duplicate/position/day-order checks under per-symbol locking before calling `kite.place_gtt()`.
   - In the UI, `Run Live` must always present an explicit confirmation dialog before sending `confirm_live: true`.
   - Keep `stoploss_status` as `planned_after_buy` unless an active sell GTT already exists; never place a sell GTT before a buy executes.
   - All automated tests (`tests/test_backend.py`) must use mocked/stubbed `KiteConnect` classes—never call real `place_gtt()` or `place_order()` in tests.
3. **Price & tick-size precision:**
   - Always fetch `tick_size` from `kite.instruments("NSE")` and round trigger/limit prices with `decimal.Decimal` (`ROUND_HALF_UP`), never floating-point string hacks.
4. **Rate-limit awareness:**
   - Respect Kite historical API rate limits (~3 requests/sec) via `HISTORICAL_REQUEST_DELAY_SECONDS` when fetching multi-stock historical data.

---

## 3. Adding New Features

- **New Backend Route:** Add service logic in `backend/<feature>_service.py`, expose a Pydantic-typed route in `backend/main.py` using `load_session()`, and handle `401` by calling `clear_session()`.
- **New Dashboard Tab:** Create `frontend/src/components/<Name>Tab.jsx` and register it in `DASHBOARD_TABS` inside `frontend/src/pages/DashboardPage.jsx`.
- **Keep Shared Live State:** If a tab depends on Algo Signals or live ticks, consume `workflow` from `useAlgoGttWorkflow` instead of opening a duplicate WebSocket.

---

## 4. Verification Commands

Run all checks after every change:

```powershell
# 1. Python syntax/compile check
.\.venv\Scripts\python.exe -m compileall -q backend tests

# 2. Backend unit & API tests (mocked KiteConnect)
.\.venv\Scripts\python.exe -m pytest -v

# 3. Frontend breakout-retest scanner tests
node --test frontend/src/utils/breakoutRetestScanner.test.mjs

# 4. Frontend production build
cd frontend; npm run build
```
