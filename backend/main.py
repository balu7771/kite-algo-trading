"""FastAPI application for Zerodha Kite Connect login and dashboard APIs."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from kiteconnect import KiteTicker
from pydantic import BaseModel, Field
import websockets

from backend.config import ALLOWED_ORIGINS, ENV_FILE
from backend.backtest_service import backtest_stock_sma
from backend.gtt_service import check_gtt_state, place_live_gtt_orders
from backend.kite_service import (
    KiteAuthError,
    build_login_url,
    fetch_profile,
    generate_access_token,
)
from backend.scanner_cache_service import fetch_ohlc_snapshot, get_scanner_data
from backend.scanner_service import scan_nifty100_sma_crossovers
from backend.token_store import clear_session, load_session, save_session

app = FastAPI(
    title="Kite Algo Trading API",
    description="Backend API for Zerodha Kite Connect authentication and account data.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    """Credentials submitted from the login form."""

    api_key: str = Field(..., min_length=1, description="Kite Connect API key")
    api_secret: str = Field(..., min_length=1, description="Kite Connect API secret")
    request_token: str = Field(..., min_length=1, description="One-time Kite request token")


class SessionStatusResponse(BaseModel):
    """Sanitized authentication status (never includes secrets or tokens)."""

    authenticated: bool
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    message: Optional[str] = None


class UserProfileResponse(BaseModel):
    """Sanitized Kite user profile returned to the dashboard."""

    user_name: str
    user_id: str
    user_shortname: str = ""
    email: str = ""
    broker: str = ""
    user_type: str = ""
    products: List[str] = Field(default_factory=list)
    exchanges: List[str] = Field(default_factory=list)
    order_types: List[str] = Field(default_factory=list)


class SignalsScanRequest(BaseModel):
    """Parameters for the Nifty 100 SMA crossover scan."""

    short_sma: int = Field(default=6, ge=1, le=100)
    long_sma: int = Field(default=30, ge=2, le=250)
    lookback_days: int = Field(default=90, ge=5, le=365)
    max_stocks: int = Field(default=25, ge=1, le=100)


class SignalItem(BaseModel):
    """Single stock crossover signal row."""

    rank: int
    ticker: str
    company: str
    crossover_type: str
    crossover_date: str
    close: float
    sma_short: float
    sma_long: float


class SignalsScanResponse(BaseModel):
    """Ranked Nifty 100 SMA crossover scan output."""

    signals: List[SignalItem] = Field(default_factory=list)
    short_sma: int
    long_sma: int
    lookback_days: int
    max_stocks: int
    scanned_count: int
    total_constituents: int
    unmapped_count: int
    failed_count: int


class LoginUrlResponse(BaseModel):
    """Generated Kite Connect login URL for obtaining a one-time request token."""

    login_url: str
    api_key: str


class BacktestRequest(BaseModel):
    """Parameters for single-stock SMA crossover backtesting."""

    ticker: str = Field(..., min_length=1, max_length=32)
    short_sma: int = Field(default=6, ge=1, le=100)
    long_sma: int = Field(default=30, ge=2, le=250)
    lookback_days: int = Field(default=365, ge=60, le=1095)
    capital: float = Field(default=5000.0, ge=500.0, le=10000000.0)


class BacktestTrade(BaseModel):
    """Simulated CNC trade entry/exit record."""

    entry_date: str
    entry_price: float
    exit_date: str
    exit_price: float
    quantity: int
    gross_pnl: float
    charges: float
    net_pnl: float
    return_pct: float
    status: str


class BacktestPoint(BaseModel):
    """Daily price, SMA, and equity curve point for charting."""

    date: str
    close: float
    sma_short: Optional[float] = None
    sma_long: Optional[float] = None
    equity: float
    signal: Optional[str] = None


class BacktestResponse(BaseModel):
    """1-year SMA crossover simulation summary, trade log, and chart series."""

    ticker: str
    short_sma: int
    long_sma: int
    lookback_days: int
    initial_capital: float
    final_equity: float
    net_pnl: float
    total_return_pct: float
    buy_and_hold_return_pct: float
    total_trades: int
    winning_trades: int
    win_rate_pct: float
    max_drawdown_pct: float
    total_charges: float
    insufficient_capital: bool = False
    trades: List[BacktestTrade] = Field(default_factory=list)
    series: List[BacktestPoint] = Field(default_factory=list)


class GttCandidateOrder(BaseModel):
    """Candidate BUY GTT order derived from an Algo Signals setup."""

    symbol: str = Field(..., min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=10000)
    buy_price: Optional[float] = None
    stoploss: Optional[float] = None
    last_price: Optional[float] = None


class GttStateRequest(BaseModel):
    """Read-only state check payload."""

    orders: List[GttCandidateOrder] = Field(default_factory=list)


class LiveGttRequest(BaseModel):
    """Confirmed live GTT placement payload."""

    confirm_live: Optional[bool] = False
    orders: List[GttCandidateOrder] = Field(default_factory=list)


class GttRowResponse(BaseModel):
    """Per-symbol state and placement status returned by GTT endpoints."""

    symbol: str
    quantity: int
    buy_price: Optional[float] = None
    stoploss: Optional[float] = None
    tick_size: float
    last_price: Optional[float] = None
    account_state: str
    position_quantity: int
    active_buy_trigger_id: Optional[str] = None
    active_stoploss_trigger_id: Optional[str] = None
    day_buy_order_id: Optional[str] = None
    day_buy_order_status: Optional[str] = None
    buy_status: str
    buy_trigger_id: Optional[str] = None
    stoploss_status: str
    stoploss_trigger_id: Optional[str] = None
    message: str


class GttListResponse(BaseModel):
    """List of evaluated or placed GTT rows."""

    orders: List[GttRowResponse] = Field(default_factory=list)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Simple health probe for local development."""
    return {"status": "ok"}


@app.get("/api/auth/login-url", response_model=LoginUrlResponse)
def get_login_url(
    api_key: Optional[str] = Query(default=None, description="Optional Kite API key"),
) -> LoginUrlResponse:
    """Generate a Kite login URL using the provided API key or `.env` fallback."""
    resolved_key = (api_key or "").strip()
    if not resolved_key and ENV_FILE.exists():
        env_values = dotenv_values(ENV_FILE)
        resolved_key = str(env_values.get("KITE_API_KEY") or "").strip()

    if not resolved_key or resolved_key == "your_api_key_here":
        raise HTTPException(
            status_code=400,
            detail="Please enter your API Key first to generate the Kite login URL.",
        )

    return LoginUrlResponse(
        login_url=build_login_url(resolved_key),
        api_key=resolved_key,
    )


@app.get("/api/auth/session", response_model=SessionStatusResponse)
def get_session_status() -> SessionStatusResponse:
    """Reuse and validate the backend-saved access token for local development."""
    stored = load_session()
    if not stored:
        return SessionStatusResponse(
            authenticated=False,
            message="No saved session found. Please log in.",
        )

    try:
        profile = fetch_profile(stored.api_key, stored.access_token)
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
            return SessionStatusResponse(
                authenticated=False,
                message="Saved Kite session expired or is invalid. Please log in again.",
            )
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return SessionStatusResponse(
        authenticated=True,
        user_id=profile["user_id"],
        user_name=profile["user_name"],
        message="Active session restored from backend.",
    )


@app.post("/api/auth/login", response_model=SessionStatusResponse)
def login(payload: LoginRequest) -> SessionStatusResponse:
    """Exchange request_token for access_token, save on backend, never return token."""
    try:
        access_token = generate_access_token(
            api_key=payload.api_key,
            api_secret=payload.api_secret,
            request_token=payload.request_token,
        )
        save_session(api_key=payload.api_key, access_token=access_token)
        profile = fetch_profile(api_key=payload.api_key, access_token=access_token)
    except KiteAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return SessionStatusResponse(
        authenticated=True,
        user_id=profile["user_id"],
        user_name=profile["user_name"],
        message="Authenticated successfully. Access token saved on backend.",
    )


@app.post("/api/auth/logout", response_model=SessionStatusResponse)
def logout() -> SessionStatusResponse:
    """Clear the saved access token on the backend."""
    clear_session()
    return SessionStatusResponse(
        authenticated=False,
        message="Logged out. Saved backend session cleared.",
    )


@app.get("/api/profile", response_model=UserProfileResponse)
def get_profile() -> UserProfileResponse:
    """Fetch the authenticated user's profile using the saved backend token."""
    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        profile = fetch_profile(stored.api_key, stored.access_token)
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return UserProfileResponse(**profile)


@app.post("/api/signals/sma-crossover", response_model=SignalsScanResponse)
def generate_sma_signals(payload: SignalsScanRequest) -> SignalsScanResponse:
    """Run the Nifty 100 SMA crossover scanner using the saved backend token."""
    if payload.short_sma >= payload.long_sma:
        raise HTTPException(
            status_code=400,
            detail="Short SMA must be smaller than Long SMA.",
        )

    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        result = scan_nifty100_sma_crossovers(
            api_key=stored.api_key,
            access_token=stored.access_token,
            short_sma=payload.short_sma,
            long_sma=payload.long_sma,
            lookback_days=payload.lookback_days,
            max_stocks=payload.max_stocks,
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return SignalsScanResponse(**result)


@app.post("/api/signals/backtest", response_model=BacktestResponse)
def run_stock_backtest(payload: BacktestRequest) -> BacktestResponse:
    """Run a historical SMA crossover simulation for a single NSE stock."""
    if payload.short_sma >= payload.long_sma:
        raise HTTPException(
            status_code=400,
            detail="Short SMA must be smaller than Long SMA.",
        )

    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        result = backtest_stock_sma(
            api_key=stored.api_key,
            access_token=stored.access_token,
            ticker=payload.ticker,
            short_sma=payload.short_sma,
            long_sma=payload.long_sma,
            lookback_days=payload.lookback_days,
            initial_capital=payload.capital,
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return BacktestResponse(**result)


@app.get("/api/scanner-data")
def scanner_data(
    refresh: bool = Query(default=False, description="Force refresh cached daily candles"),
) -> Dict[str, Any]:
    """Return cached Nifty 100 daily candles and metadata for Algo Signals."""
    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        return get_scanner_data(
            api_key=stored.api_key,
            access_token=stored.access_token,
            force_refresh=refresh,
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.get("/api/ohlc")
def ohlc_snapshot(
    symbols: str = Query(..., description="Comma-separated NSE symbols"),
) -> Dict[str, Any]:
    """Return an OHLC/LTP snapshot for the requested symbols."""
    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    symbol_list = [s.strip() for s in symbols.split(",") if s.strip()]
    if not symbol_list:
        return {"quotes": {}}

    try:
        quotes = fetch_ohlc_snapshot(
            api_key=stored.api_key,
            access_token=stored.access_token,
            symbols=symbol_list,
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return {"quotes": quotes}


@app.post("/api/algo-orders/gtt-state", response_model=GttListResponse)
def algo_orders_gtt_state(payload: GttStateRequest) -> GttListResponse:
    """Read-only Kite state check for candidate GTT orders."""
    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        rows = check_gtt_state(
            api_key=stored.api_key,
            access_token=stored.access_token,
            orders=[item.model_dump() for item in payload.orders],
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return GttListResponse(orders=[GttRowResponse(**row) for row in rows])


@app.post("/api/algo-orders/live-gtt", response_model=GttListResponse)
def algo_orders_live_gtt(payload: LiveGttRequest) -> GttListResponse:
    """Place single-leg CNC BUY GTT orders on Kite when `confirm_live` is true."""
    if payload.confirm_live is not True:
        raise HTTPException(
            status_code=400,
            detail="confirm_live must be true to place live GTT orders.",
        )

    stored = load_session()
    if not stored:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in first.",
        )

    try:
        rows = place_live_gtt_orders(
            api_key=stored.api_key,
            access_token=stored.access_token,
            orders=[item.model_dump() for item in payload.orders],
        )
    except KiteAuthError as exc:
        if exc.status_code == 401:
            clear_session()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return GttListResponse(orders=[GttRowResponse(**row) for row in rows])


@app.websocket("/ws/ticks")
async def websocket_ticks(
    websocket: WebSocket,
    tokens: str = Query(default=""),
    mode: str = Query(default="full"),
) -> None:
    """Relay live Kite Connect ticker ticks for subscribed instrument tokens."""
    await websocket.accept()

    stored = load_session()
    if not stored:
        await websocket.send_json(
            {"type": "status", "status": "error", "message": "Not authenticated."}
        )
        await websocket.close(code=4401)
        return

    token_ints: List[int] = []
    for raw in tokens.split(","):
        cleaned = raw.strip()
        if cleaned.isdigit():
            token_ints.append(int(cleaned))
    token_ints = list(dict.fromkeys(token_ints))

    if not token_ints:
        await websocket.send_json(
            {"type": "status", "status": "idle", "message": "No tokens to subscribe."}
        )
        await websocket.close(code=1000)
        return

    stream_mode = mode if mode in {"full", "quote", "ltp"} else "full"
    kite_ws_url = (
        f"wss://ws.kite.trade?api_key={stored.api_key}"
        f"&access_token={stored.access_token}"
    )
    parser = KiteTicker(stored.api_key, stored.access_token)

    try:
        async with websockets.connect(
            kite_ws_url,
            additional_headers={"X-Kite-Version": "3"},
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
        ) as kite_ws:
            await kite_ws.send(json.dumps({"a": "subscribe", "v": token_ints}))
            await kite_ws.send(
                json.dumps({"a": "mode", "v": [stream_mode, token_ints]})
            )
            await websocket.send_json(
                {
                    "type": "status",
                    "status": "connected",
                    "subscribed": len(token_ints),
                    "mode": stream_mode,
                }
            )

            async def forward_upstream() -> None:
                async for message in kite_ws:
                    if isinstance(message, bytes):
                        ticks = parser._parse_binary(message)
                        if ticks:
                            await websocket.send_text(
                                json.dumps({"type": "ticks", "ticks": ticks}, default=str)
                            )
                    elif isinstance(message, str) and message:
                        await websocket.send_text(message)

            async def watch_client() -> None:
                while True:
                    await websocket.receive_text()

            upstream_task = asyncio.create_task(forward_upstream())
            client_task = asyncio.create_task(watch_client())
            done, pending = await asyncio.wait(
                [upstream_task, client_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await websocket.send_json(
                {
                    "type": "status",
                    "status": "error",
                    "message": f"Live tick stream unavailable: {exc}",
                }
            )
            await websocket.close(code=1011)
        except Exception:
            pass
