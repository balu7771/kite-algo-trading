# Zerodha Kite Connect — React + FastAPI Starter

A clean, dark-mode **React + Vite** dashboard backed by **Python FastAPI** and the official **Kite Connect SDK**.

## Key Features

- **Secure Backend-Only Token Handling**: Your `request_token` and `api_secret` are exchanged for an `access_token` on the FastAPI backend. The `access_token` is persisted server-side (`backend/.kite_session.json` and `KITE_ACCESS_TOKEN` in `.env`) and is **never** sent to or stored in the browser.
- **Session Reuse in Local Development**: Refreshing the browser, editing React components, or restarting FastAPI reuses the saved backend token automatically so you do not have to log in after every code change.
- **Tabbed Dark-Mode Dashboard**:
  - **User** tab displaying **User Name**, **User ID**, **Products**, and **Exchanges** fetched from `GET /api/profile`.
  - **Signals** tab with a **Nifty 100 SMA Crossover Scanner** (`POST /api/signals/sma-crossover`) that loads constituents from the official Nifty Indices CSV, maps symbols to Kite NSE instrument tokens, fetches daily historical candles, detects Bullish/Bearish crossovers, and ranks results by most recent crossover date first. Clicking any row opens a **1-Year Backtest Drawer** (`POST /api/signals/backtest`) simulating `CNC` trades with estimated Zerodha fees, win rate, max drawdown, and an SMA chart.
  - **Algo Signals** tab with a high-volume breakout and midpoint-retest scanner (`GET /api/scanner-data`, `GET /api/ohlc`, `WS /ws/ticks`) plus a **Run Live** button with an explicit confirmation dialog before placing GTTs.
  - **GTT Placement** tab displaying read-only account state (`POST /api/algo-orders/gtt-state`) and confirmed single-leg `CNC` BUY GTT results (`POST /api/algo-orders/live-gtt`) with `Decimal` tick-size rounding, duplicate-order protection, and `planned_after_buy` stoploss tracking.
  - Starter **Strategies & Customize** tab.
- **Easy to Customize**: Theme colors live in CSS custom properties inside `frontend/src/styles/theme.css`, and dashboard tabs are defined declaratively in `frontend/src/pages/DashboardPage.jsx`.

---

## Documentation

- **[AI_INSTRUCTIONS.md](AI_INSTRUCTIONS.md)** — Architecture overview, security invariants, trading safety rules, and verification commands for AI assistants and contributors.
- **[docs/PROMPTS.md](docs/PROMPTS.md)** — The chronological prompts used to build each feature of this dashboard.

---

## Project Structure

```text
kite-algo-trading/
├── backend/
│   ├── backtest_service.py      # 1-year CNC SMA crossover backtester
│   ├── config.py                # Paths & CORS settings
│   ├── gtt_service.py           # Kite GTT state checks & confirmed BUY GTT placement
│   ├── kite_service.py          # KiteConnect SDK wrapper
│   ├── main.py                  # FastAPI REST + /ws/ticks WebSocket routes
│   ├── scanner_cache_service.py # Cached Nifty 100 daily candles & OHLC snapshots
│   ├── scanner_service.py       # Nifty 100 CSV loader & SMA crossover scanner
│   └── token_store.py           # Server-side token persistence
├── docs/
│   └── PROMPTS.md               # Build prompts history
├── frontend/
│   ├── src/
│   │   ├── api/client.js                  # Fetch wrapper for /api/*
│   │   ├── components/                    # UserTab, SignalsTab, AlgoSignalsTab, GTTPlacementTab, BacktestDrawer, StrategiesTab
│   │   ├── hooks/useAlgoGttWorkflow.js    # Shared Algo Signals, /ws/ticks & GTT state
│   │   ├── pages/                         # LoginPage, DashboardPage
│   │   ├── styles/                        # theme.css & global.css
│   │   └── utils/breakoutRetestScanner.js # Breakout + midpoint-retest scanner & .test.mjs
│   ├── package.json
│   └── vite.config.js                     # Proxies /api and /ws to FastAPI on port 8000
├── tests/
│   └── test_backend.py
├── .env.example
├── .gitignore
├── AI_INSTRUCTIONS.md
└── requirements.txt
```

---

## Setup & Run Instructions

### 1. Backend Setup (FastAPI)

From the project root (`kite-algo-trading`):

1. Create and activate the Python virtual environment (if not already created):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install Python dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. (Optional) Copy `.env.example` to `.env` if you want `.env` updated with your daily `KITE_ACCESS_TOKEN`:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Start the FastAPI server on port `8000`:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --reload-dir backend --port 8000
   ```

   API docs will be available at `http://127.0.0.1:8000/docs`.

---

### 2. Frontend Setup (React + Vite)

Open a second terminal in `frontend/`:

1. Install Node dependencies:

   ```powershell
   cd frontend
   npm install
   ```

2. Start the Vite development server on port `5173`:

   ```powershell
   npm run dev
   ```

3. Open `http://localhost:5173` in your browser.

---

## How to Log In with Kite Connect

1. On the **Login** page, click **Generate Login URL** (it uses the **API Key** you typed or falls back to `KITE_API_KEY` in `.env` and fills the API Key field if blank).
2. Click **Open Kite Login** (or copy the generated URL) and complete your Zerodha login in the new tab.
3. After Zerodha redirects to your configured Redirect URL, copy the `request_token` query parameter from the browser address bar (for example `https://127.0.0.1/?request_token=YOUR_TOKEN&action=login&status=success`).
4. Paste your **API Key**, **API Secret**, and **Request Token** into the form and click **Login**.
5. You will be redirected to the **Dashboard** with the **User** tab open.

> **Note:** Zerodha Kite Connect access tokens expire daily (around 6:00 AM IST). When a saved token expires, the app automatically clears the stale session and returns you to the login screen.

---

## Running Backend Tests & Production Build

Run backend unit tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Run frontend breakout-retest scanner tests:

```powershell
node --test frontend/src/utils/breakoutRetestScanner.test.mjs
```

Build the frontend for production:

```powershell
cd frontend
npm run build
```

> **Disclaimer:** This project is for educational and research use. Always backtest strategies, verify orders in Zerodha Kite, and use proper risk management before placing real trades.

---

## Customizing the UI

- **Colors & Accent**: Edit variables in `frontend/src/styles/theme.css` (e.g. `--accent-primary`, `--bg-canvas`, `--bg-surface`).
- **Add Dashboard Tabs**: Add a new endpoint in `backend/main.py` and register a new tab object in `DASHBOARD_TABS` in `frontend/src/pages/DashboardPage.jsx`.
