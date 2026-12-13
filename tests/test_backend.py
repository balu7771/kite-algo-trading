"""Unit and API tests for FastAPI Kite Connect backend."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend import (
    backtest_service,
    gtt_service,
    kite_service,
    main,
    scanner_cache_service,
    scanner_service,
    token_store,
)


class FakeKiteConnect:
    """In-memory stub for KiteConnect SDK."""

    last_instance: "FakeKiteConnect | None" = None

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key
        self.access_token: str | None = None
        FakeKiteConnect.last_instance = self

    def set_access_token(self, access_token: str) -> None:
        self.access_token = access_token

    def login_url(self) -> str:
        return f"https://kite.zerodha.com/connect/login?api_key={self.api_key}&v=3"

    def generate_session(self, request_token: str, api_secret: str) -> dict[str, Any]:
        if request_token == "bad-token":
            raise kite_service.TokenException("Invalid request_token")
        return {
            "access_token": "secret-access-token-123",
            "user_id": "AB1234",
            "user_name": "Demo Trader",
        }

    def profile(self) -> dict[str, Any]:
        if self.access_token == "expired-token":
            raise kite_service.TokenException("Token expired")
        return {
            "user_id": "AB1234",
            "user_name": "Demo Trader",
            "user_shortname": "Demo",
            "email": "trader@example.com",
            "broker": "ZERODHA",
            "user_type": "individual",
            "products": ["CNC", "NRML", "MIS"],
            "exchanges": ["NSE", "BSE", "NFO"],
            "order_types": ["MARKET", "LIMIT", "SL", "SL-M"],
        }


@pytest.fixture
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Point token_store to temporary session and .env files."""
    session_file = tmp_path / ".kite_session.json"
    env_file = tmp_path / ".env"
    env_file.write_text("KITE_API_KEY=env-key\nKITE_ACCESS_TOKEN=\n", encoding="utf-8")

    monkeypatch.setattr(token_store, "SESSION_FILE", session_file)
    monkeypatch.setattr(token_store, "ENV_FILE", env_file)
    monkeypatch.setattr(main, "ENV_FILE", env_file)
    monkeypatch.setattr(
        token_store.load_session,
        "__defaults__",
        (session_file, env_file),
    )
    monkeypatch.setattr(
        token_store.save_session,
        "__defaults__",
        (session_file, env_file),
    )
    monkeypatch.setattr(
        token_store.clear_session,
        "__defaults__",
        (session_file, env_file),
    )
    monkeypatch.setattr(kite_service, "KiteConnect", FakeKiteConnect)
    return session_file, env_file


def test_login_saves_token_on_backend_and_never_returns_it(
    isolated_storage: tuple[Path, Path],
) -> None:
    session_file, env_file = isolated_storage
    client = TestClient(main.app)

    response = client.post(
        "/api/auth/login",
        json={
            "api_key": "my-api-key",
            "api_secret": "my-api-secret",
            "request_token": "valid-req-token",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["authenticated"] is True
    assert body["user_id"] == "AB1234"
    assert body["user_name"] == "Demo Trader"
    assert "access_token" not in body
    assert "api_secret" not in body
    assert "secret-access-token-123" not in response.text
    assert "my-api-secret" not in response.text

    saved = json.loads(session_file.read_text(encoding="utf-8"))
    assert saved["api_key"] == "my-api-key"
    assert saved["access_token"] == "secret-access-token-123"
    assert "secret-access-token-123" in env_file.read_text(encoding="utf-8")


def test_session_reuses_saved_token_across_reloads(
    isolated_storage: tuple[Path, Path],
) -> None:
    session_file, _ = isolated_storage
    token_store.save_session("persisted-key", "persisted-token")
    assert session_file.exists()

    client = TestClient(main.app)
    session_resp = client.get("/api/auth/session")
    assert session_resp.status_code == 200
    assert session_resp.json()["authenticated"] is True
    assert "persisted-token" not in session_resp.text

    profile_resp = client.get("/api/profile")
    assert profile_resp.status_code == 200
    profile = profile_resp.json()
    assert profile["user_name"] == "Demo Trader"
    assert profile["user_id"] == "AB1234"
    assert profile["products"] == ["CNC", "NRML", "MIS"]
    assert profile["exchanges"] == ["NSE", "BSE", "NFO"]
    assert "persisted-token" not in profile_resp.text


def test_expired_token_clears_session_and_requires_login(
    isolated_storage: tuple[Path, Path],
) -> None:
    session_file, _ = isolated_storage
    token_store.save_session("persisted-key", "expired-token")

    client = TestClient(main.app)
    session_resp = client.get("/api/auth/session")
    assert session_resp.status_code == 200
    assert session_resp.json()["authenticated"] is False
    assert not session_file.exists()

    profile_resp = client.get("/api/profile")
    assert profile_resp.status_code == 401


def test_logout_clears_saved_session(isolated_storage: tuple[Path, Path]) -> None:
    session_file, _ = isolated_storage
    token_store.save_session("persisted-key", "persisted-token")

    client = TestClient(main.app)
    logout_resp = client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json()["authenticated"] is False
    assert not session_file.exists()


def test_login_url_uses_query_or_env_fallback(
    isolated_storage: tuple[Path, Path],
) -> None:
    client = TestClient(main.app)

    env_resp = client.get("/api/auth/login-url")
    assert env_resp.status_code == 200
    assert env_resp.json() == {
        "login_url": "https://kite.zerodha.com/connect/login?api_key=env-key&v=3",
        "api_key": "env-key",
    }

    custom_resp = client.get("/api/auth/login-url?api_key=typed-key")
    assert custom_resp.status_code == 200
    assert custom_resp.json() == {
        "login_url": "https://kite.zerodha.com/connect/login?api_key=typed-key&v=3",
        "api_key": "typed-key",
    }


def _make_candles(closes: list[float], end_date: datetime) -> list[dict[str, Any]]:
    """Build daily candle records ending on `end_date`."""
    total = len(closes)
    return [
        {
            "date": end_date - timedelta(days=total - 1 - idx),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1000,
        }
        for idx, close in enumerate(closes)
    ]


def test_parse_nifty100_csv_and_instrument_mapping() -> None:
    csv_text = (
        "\ufeffCompany Name,Industry,Symbol,Series,ISIN Code\n"
        "Dummy Co,Other,DUMMYSTOCK,EQ,INE000000000\n"
        "Reliance Industries Ltd.,Oil Gas,RELIANCE,EQ,INE002A01018\n"
        "Tata Consultancy Services Ltd.,IT,TCS,EQ,INE467B01029\n"
    )
    constituents = scanner_service.parse_nifty100_csv(csv_text)
    assert [c.symbol for c in constituents] == ["RELIANCE", "TCS"]
    assert constituents[0].company == "Reliance Industries Ltd."

    token_map = scanner_service.build_nse_instrument_map(
        [
            {"tradingsymbol": "RELIANCE", "instrument_token": 738561, "segment": "NSE", "instrument_type": "EQ"},
            {"tradingsymbol": "TCS", "instrument_token": 2953217, "segment": "NSE", "instrument_type": "EQ"},
        ]
    )
    assert token_map == {"RELIANCE": 738561, "TCS": 2953217}


def test_signals_endpoint_detects_crossovers_and_ranks_most_recent_first(
    isolated_storage: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_store.save_session("persisted-key", "persisted-token")
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    # Stock A (INFY): recent bullish crossover (crossed on `today`)
    bullish_closes = [100.0] * 35 + [90.0] * 10 + [130.0] * 6
    # Stock B (TCS): older bearish crossover (crossed 4 days ago)
    bearish_closes = [100.0] * 35 + [140.0] * 10 + [80.0] * 6 + [80.0] * 4

    class ScannerKiteStub(FakeKiteConnect):
        def instruments(self, exchange: str | None = None) -> list[dict[str, Any]]:
            return [
                {"tradingsymbol": "TCS", "instrument_token": 101, "segment": "NSE", "instrument_type": "EQ"},
                {"tradingsymbol": "INFY", "instrument_token": 102, "segment": "NSE", "instrument_type": "EQ"},
            ]

        def historical_data(
            self,
            instrument_token: int,
            from_date: Any,
            to_date: Any,
            interval: str,
        ) -> list[dict[str, Any]]:
            if instrument_token == 101:
                return _make_candles(bearish_closes, today)
            return _make_candles(bullish_closes, today)

    monkeypatch.setattr(scanner_service, "create_kite_client", lambda api_key, access_token=None: ScannerKiteStub(api_key))
    monkeypatch.setattr(
        scanner_service,
        "fetch_nifty100_constituents",
        lambda force_refresh=False: [
            scanner_service.NiftyConstituent(symbol="TCS", company="Tata Consultancy Services Ltd."),
            scanner_service.NiftyConstituent(symbol="INFY", company="Infosys Ltd."),
        ],
    )
    monkeypatch.setattr(scanner_service, "_instruments_cache", None)
    monkeypatch.setattr(scanner_service, "HISTORICAL_REQUEST_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(
        scanner_service.scan_nifty100_sma_crossovers,
        "__defaults__",
        (6, 30, 90, 25, 0.0),
    )

    client = TestClient(main.app)
    resp = client.post(
        "/api/signals/sma-crossover",
        json={"short_sma": 6, "long_sma": 30, "lookback_days": 90, "max_stocks": 10},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["scanned_count"] == 2
    assert len(data["signals"]) == 2

    # INFY crossed more recently than TCS, so Rank 1 is INFY (Bullish) and Rank 2 is TCS (Bearish)
    first, second = data["signals"]
    assert first["rank"] == 1
    assert first["ticker"] == "INFY"
    assert first["company"] == "Infosys Ltd."
    assert first["crossover_type"] == "Bullish"
    assert first["sma_short"] > first["sma_long"]

    assert second["rank"] == 2
    assert second["ticker"] == "TCS"
    assert second["crossover_type"] == "Bearish"
    assert second["sma_short"] < second["sma_long"]
    assert first["crossover_date"] > second["crossover_date"]


def test_signals_endpoint_validates_sma_periods(
    isolated_storage: tuple[Path, Path],
) -> None:
    token_store.save_session("persisted-key", "persisted-token")
    client = TestClient(main.app)

    resp = client.post(
        "/api/signals/sma-crossover",
        json={"short_sma": 30, "long_sma": 6, "lookback_days": 90, "max_stocks": 25},
    )
    assert resp.status_code == 400
    assert "Short SMA" in resp.json()["detail"]


def test_backtest_endpoint_simulates_trades_and_metrics(
    isolated_storage: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_store.save_session("persisted-key", "persisted-token")
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    # Warm-up (40 days flat) -> rally (bullish entry) -> dip (bearish exit) -> recovery
    closes = [100.0] * 45 + [90.0] * 8 + [130.0] * 12 + [85.0] * 12 + [115.0] * 8

    class BacktestKiteStub(FakeKiteConnect):
        def instruments(self, exchange: str | None = None) -> list[dict[str, Any]]:
            return [
                {"tradingsymbol": "CANBK", "instrument_token": 555, "segment": "NSE", "instrument_type": "EQ"},
            ]

        def historical_data(
            self,
            instrument_token: int,
            from_date: Any,
            to_date: Any,
            interval: str,
        ) -> list[dict[str, Any]]:
            assert instrument_token == 555
            return _make_candles(closes, today)

    monkeypatch.setattr(
        backtest_service,
        "create_kite_client",
        lambda api_key, access_token=None: BacktestKiteStub(api_key),
    )
    monkeypatch.setattr(scanner_service, "_instruments_cache", None)

    client = TestClient(main.app)
    resp = client.post(
        "/api/signals/backtest",
        json={
            "ticker": "CANBK",
            "short_sma": 6,
            "long_sma": 30,
            "lookback_days": 365,
            "capital": 5000,
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["ticker"] == "CANBK"
    assert data["initial_capital"] == 5000.0
    assert data["total_trades"] >= 1
    assert data["total_charges"] > 0
    assert data["max_drawdown_pct"] >= 0
    assert len(data["series"]) > 0
    assert data["trades"][0]["quantity"] >= 1
    assert "net_pnl" in data["trades"][0]


def test_backtest_flags_insufficient_capital_for_expensive_stock() -> None:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    closes = [10000.0] * 40 + [9000.0] * 8 + [12000.0] * 10
    candles = _make_candles(closes, today)

    result = backtest_service.run_sma_backtest_on_candles(
        candles=candles,
        ticker="EXPENSIVE",
        short_sma=6,
        long_sma=30,
        lookback_days=365,
        initial_capital=5000.0,
        reference_now=today,
    )

    assert result["total_trades"] == 0
    assert result["insufficient_capital"] is True
    assert result["final_equity"] == 5000.0


def test_scanner_data_caches_payload_and_includes_nifty_flags(
    isolated_storage: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_store.save_session("persisted-key", "persisted-token")
    cache_file = tmp_path / ".scanner_cache.json"
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    calls = {"historical": 0}

    class CacheKiteStub(FakeKiteConnect):
        def instruments(self, exchange: str | None = None) -> list[dict[str, Any]]:
            return [
                {"tradingsymbol": "INFY", "instrument_token": 408065, "segment": "NSE", "instrument_type": "EQ"},
            ]

        def historical_data(
            self,
            instrument_token: int,
            from_date: Any,
            to_date: Any,
            interval: str,
        ) -> list[dict[str, Any]]:
            calls["historical"] += 1
            return _make_candles([100.0 + i for i in range(30)], today)

    monkeypatch.setattr(
        scanner_cache_service,
        "create_kite_client",
        lambda api_key, access_token=None: CacheKiteStub(api_key),
    )
    monkeypatch.setattr(
        scanner_cache_service,
        "fetch_nifty100_constituents",
        lambda force_refresh=False: [
            scanner_service.NiftyConstituent(symbol="INFY", company="Infosys Ltd."),
        ],
    )
    monkeypatch.setattr(
        scanner_cache_service,
        "fetch_nifty50_symbols",
        lambda force_refresh=False: {"INFY"},
    )
    monkeypatch.setattr(scanner_service, "_instruments_cache", None)
    monkeypatch.setattr(scanner_cache_service, "SCANNER_CACHE_FILE", cache_file)
    monkeypatch.setattr(
        scanner_cache_service.get_scanner_data,
        "__defaults__",
        (False, cache_file, 0.0),
    )

    client = TestClient(main.app)
    first = client.get("/api/scanner-data")
    assert first.status_code == 200
    body = first.json()
    assert body["metadata"]["cached"] is False
    assert body["metadata"]["total_stocks"] == 1
    stock = body["stocks"][0]
    assert stock["symbol"] == "INFY"
    assert stock["company_name"] == "Infosys Ltd."
    assert stock["instrument_token"] == 408065
    assert stock["nifty_50"] is True
    assert stock["nifty_100"] is True
    assert len(stock["candles"]) == 30
    assert calls["historical"] == 1

    # Second call should read from disk cache without calling Kite historical_data
    second = client.get("/api/scanner-data")
    assert second.status_code == 200
    assert second.json()["metadata"]["cached"] is True
    assert calls["historical"] == 1


def test_ohlc_endpoint_returns_last_price_quotes(
    isolated_storage: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_store.save_session("persisted-key", "persisted-token")

    class OhlcKiteStub(FakeKiteConnect):
        def ohlc(self, instruments: list[str]) -> dict[str, Any]:
            assert instruments == ["NSE:INFY", "NSE:TCS"]
            return {
                "NSE:INFY": {"instrument_token": 408065, "last_price": 1228.5, "ohlc": {"close": 1220.0}},
                "NSE:TCS": {"instrument_token": 2953217, "last_price": 2671.0, "ohlc": {"close": 2660.0}},
            }

    monkeypatch.setattr(
        scanner_cache_service,
        "create_kite_client",
        lambda api_key, access_token=None: OhlcKiteStub(api_key),
    )

    client = TestClient(main.app)
    resp = client.get("/api/ohlc?symbols=INFY,TCS")
    assert resp.status_code == 200
    quotes = resp.json()["quotes"]
    assert quotes["INFY"]["last_price"] == 1228.5
    assert quotes["TCS"]["instrument_token"] == 2953217


def test_gtt_state_and_live_gtt_placement_with_duplicate_prevention(
    isolated_storage: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_store.save_session("persisted-key", "persisted-token")

    placed_calls: list[dict[str, Any]] = []
    active_gtts: list[dict[str, Any]] = [
        {
            "id": 9001,
            "status": "active",
            "condition": {"exchange": "NSE", "tradingsymbol": "ACTIVEBUY", "trigger_values": [500.0]},
            "orders": [{"transaction_type": "BUY"}],
        },
        {
            "id": 9002,
            "status": "active",
            "condition": {"exchange": "NSE", "tradingsymbol": "HELDSTOCK", "trigger_values": [190.0]},
            "orders": [{"transaction_type": "SELL"}],
        },
    ]

    class GttKiteStub(FakeKiteConnect):
        GTT_TYPE_SINGLE = "single"
        GTT_TYPE_OCO = "two-leg"

        def instruments(self, exchange: str | None = None) -> list[dict[str, Any]]:
            return [
                {"tradingsymbol": "SIEMENS", "instrument_token": 806401, "tick_size": 0.1, "segment": "NSE", "instrument_type": "EQ"},
                {"tradingsymbol": "TORNTPHARM", "instrument_token": 900609, "tick_size": 0.5, "segment": "NSE", "instrument_type": "EQ"},
                {"tradingsymbol": "ACTIVEBUY", "instrument_token": 1001, "tick_size": 0.05, "segment": "NSE", "instrument_type": "EQ"},
                {"tradingsymbol": "DAYORD", "instrument_token": 1002, "tick_size": 0.05, "segment": "NSE", "instrument_type": "EQ"},
                {"tradingsymbol": "HELDSTOCK", "instrument_token": 1003, "tick_size": 0.05, "segment": "NSE", "instrument_type": "EQ"},
            ]

        def get_gtts(self) -> list[dict[str, Any]]:
            return list(active_gtts)

        def orders(self) -> list[dict[str, Any]]:
            return [
                {
                    "order_id": "2612110001",
                    "exchange": "NSE",
                    "tradingsymbol": "DAYORD",
                    "transaction_type": "BUY",
                    "product": "CNC",
                    "status": "OPEN",
                },
                {
                    "order_id": "2612110002",
                    "exchange": "NSE",
                    "tradingsymbol": "SIEMENS",
                    "transaction_type": "BUY",
                    "product": "CNC",
                    "status": "CANCELLED",
                },
            ]

        def positions(self) -> dict[str, Any]:
            return {"net": [], "day": []}

        def holdings(self) -> list[dict[str, Any]]:
            return [
                {"tradingsymbol": "HELDSTOCK", "exchange": "NSE", "quantity": 3, "t1_quantity": 0},
            ]

        def place_gtt(
            self,
            trigger_type: str,
            tradingsymbol: str,
            exchange: str,
            trigger_values: list[float],
            last_price: float,
            orders: list[dict[str, Any]],
        ) -> dict[str, Any]:
            placed_calls.append(
                {
                    "trigger_type": trigger_type,
                    "tradingsymbol": tradingsymbol,
                    "exchange": exchange,
                    "trigger_values": trigger_values,
                    "last_price": last_price,
                    "orders": orders,
                }
            )
            new_id = 77700 + len(placed_calls)
            active_gtts.append(
                {
                    "id": new_id,
                    "status": "active",
                    "condition": {
                        "exchange": exchange,
                        "tradingsymbol": tradingsymbol,
                        "trigger_values": trigger_values,
                    },
                    "orders": orders,
                }
            )
            return {"trigger_id": new_id}

    monkeypatch.setattr(
        gtt_service,
        "create_kite_client",
        lambda api_key, access_token=None: GttKiteStub(api_key),
    )
    monkeypatch.setattr(gtt_service, "_tick_size_cache", None)

    client = TestClient(main.app)

    # 1. Read-only gtt-state check must never place GTTs
    state_resp = client.post(
        "/api/algo-orders/gtt-state",
        json={
            "orders": [
                {"symbol": "SIEMENS", "quantity": 1, "buy_price": 3903.33, "stoploss": 3708.1, "last_price": 4043},
                {"symbol": "TORNTPHARM", "quantity": 1, "buy_price": 4910.2, "stoploss": 4664.69, "last_price": 4991.5},
                {"symbol": "ACTIVEBUY", "quantity": 1, "buy_price": 500.0, "stoploss": 475.0, "last_price": 510.0},
                {"symbol": "DAYORD", "quantity": 1, "buy_price": 300.0, "stoploss": 285.0, "last_price": 305.0},
                {"symbol": "HELDSTOCK", "quantity": 1, "buy_price": 200.0, "stoploss": 190.0, "last_price": 205.0},
                {"symbol": "WAITLTP", "quantity": 1, "buy_price": 100.0, "stoploss": 95.0, "last_price": None},
                {"symbol": "NOBUY", "quantity": 1, "buy_price": None, "stoploss": None, "last_price": 100.0},
            ]
        },
    )
    assert state_resp.status_code == 200
    assert len(placed_calls) == 0

    rows = {r["symbol"]: r for r in state_resp.json()["orders"]}
    assert rows["SIEMENS"]["buy_price"] == 3903.3
    assert rows["SIEMENS"]["stoploss"] == 3708.1
    assert rows["SIEMENS"]["tick_size"] == 0.1
    assert rows["SIEMENS"]["buy_status"] == "ready"
    assert rows["SIEMENS"]["account_state"] == "clear"

    # TORNTPHARM tick_size is 0.5 -> 4910.2 rounds to 4910.0; 4910.0 * 0.95 = 4664.5
    assert rows["TORNTPHARM"]["buy_price"] == 4910.0
    assert rows["TORNTPHARM"]["stoploss"] == 4664.5
    assert rows["TORNTPHARM"]["tick_size"] == 0.5

    assert rows["ACTIVEBUY"]["buy_status"] == "already_active"
    assert rows["ACTIVEBUY"]["active_buy_trigger_id"] == "9001"
    assert rows["DAYORD"]["account_state"] == "day_buy_order_exists"
    assert rows["DAYORD"]["buy_status"] == "blocked"
    assert rows["HELDSTOCK"]["account_state"] == "position_exists"
    assert rows["HELDSTOCK"]["position_quantity"] == 3
    assert rows["HELDSTOCK"]["active_stoploss_trigger_id"] == "9002"
    assert rows["HELDSTOCK"]["stoploss_status"] == "already_active"
    assert rows["WAITLTP"]["buy_status"] == "waiting_for_ltp"
    assert rows["NOBUY"]["buy_status"] == "not_available"

    # 2. confirm_live=False must reject without placing any GTT
    reject_resp = client.post(
        "/api/algo-orders/live-gtt",
        json={"confirm_live": False, "orders": [{"symbol": "SIEMENS", "quantity": 1, "buy_price": 3903.3, "last_price": 4043}]},
    )
    assert reject_resp.status_code == 400
    assert len(placed_calls) == 0

    # 3. confirm_live=True places GTT only for ready rows
    live_resp = client.post(
        "/api/algo-orders/live-gtt",
        json={
            "confirm_live": True,
            "orders": [
                {"symbol": "SIEMENS", "quantity": 1, "buy_price": 3903.3, "last_price": 4043},
                {"symbol": "HELDSTOCK", "quantity": 1, "buy_price": 200.0, "last_price": 205.0},
            ],
        },
    )
    assert live_resp.status_code == 200
    assert len(placed_calls) == 1
    assert placed_calls[0]["tradingsymbol"] == "SIEMENS"
    assert placed_calls[0]["trigger_values"] == [3903.3]
    assert placed_calls[0]["orders"][0]["transaction_type"] == "BUY"
    assert placed_calls[0]["orders"][0]["product"] == "CNC"

    live_rows = {r["symbol"]: r for r in live_resp.json()["orders"]}
    assert live_rows["SIEMENS"]["buy_status"] == "success"
    assert live_rows["SIEMENS"]["buy_trigger_id"] == "77701"
    assert live_rows["SIEMENS"]["stoploss_status"] == "planned_after_buy"
    assert live_rows["HELDSTOCK"]["buy_status"] == "blocked"

    # 4. Repeating live-gtt for SIEMENS must skip duplicate placement
    repeat_resp = client.post(
        "/api/algo-orders/live-gtt",
        json={"confirm_live": True, "orders": [{"symbol": "SIEMENS", "quantity": 1, "buy_price": 3903.3, "last_price": 4043}]},
    )
    assert repeat_resp.status_code == 200
    assert len(placed_calls) == 1
    repeat_row = repeat_resp.json()["orders"][0]
    assert repeat_row["buy_status"] == "already_active"
    assert repeat_row["active_buy_trigger_id"] == "77701"
