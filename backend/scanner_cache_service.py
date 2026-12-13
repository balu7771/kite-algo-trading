"""Scanner cache, OHLC snapshot, and Nifty index helpers for Algo Signals."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from kiteconnect.exceptions import (
    KiteException,
    NetworkException,
    PermissionException,
    TokenException,
)
import requests

from backend.kite_service import KiteAuthError, create_kite_client
from backend.scanner_service import (
    CACHE_TTL_SECONDS,
    HISTORICAL_REQUEST_DELAY_SECONDS,
    _normalize_date,
    fetch_nifty100_constituents,
    fetch_nse_instrument_map,
    parse_nifty100_csv,
)

NIFTY50_CSV_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"
SCANNER_CACHE_FILE = Path(__file__).resolve().parent / ".scanner_cache.json"
SCANNER_CACHE_TTL_SECONDS = 4 * 3600
SCANNER_LOOKBACK_CALENDAR_DAYS = 95

_nifty50_cache: tuple[float, set[str]] | None = None


def fetch_nifty50_symbols(force_refresh: bool = False) -> set[str]:
    """Fetch Nifty 50 symbols for index membership flags; falls back cleanly."""
    global _nifty50_cache
    now = time.monotonic()
    if (
        not force_refresh
        and _nifty50_cache is not None
        and (now - _nifty50_cache[0]) < CACHE_TTL_SECONDS
    ):
        return _nifty50_cache[1]

    try:
        response = requests.get(
            NIFTY50_CSV_URL,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "text/csv,application/csv,text/plain,*/*",
            },
            timeout=8,
        )
        response.raise_for_status()
        symbols = {c.symbol for c in parse_nifty100_csv(response.text)}
        _nifty50_cache = (now, symbols)
        return symbols
    except requests.RequestException:
        return _nifty50_cache[1] if _nifty50_cache is not None else set()


def _load_cached_scanner_payload(
    cache_file: Path = SCANNER_CACHE_FILE,
    ttl_seconds: int = SCANNER_CACHE_TTL_SECONDS,
) -> Optional[Dict[str, Any]]:
    """Return cached scanner data if present and within TTL."""
    if not cache_file.exists():
        return None
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        generated_raw = payload.get("metadata", {}).get("generated_at")
        if not generated_raw or not payload.get("stocks"):
            return None
        generated_at = datetime.fromisoformat(str(generated_raw))
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=timezone.utc)
        age_seconds = (datetime.now(timezone.utc) - generated_at).total_seconds()
        if age_seconds <= ttl_seconds:
            payload["metadata"]["cached"] = True
            return payload
    except (OSError, ValueError, TypeError):
        return None
    return None


def _save_scanner_cache(
    payload: Dict[str, Any],
    cache_file: Path = SCANNER_CACHE_FILE,
) -> None:
    """Persist scanner data payload to disk."""
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(payload), encoding="utf-8")


def get_scanner_data(
    api_key: str,
    access_token: str,
    force_refresh: bool = False,
    cache_file: Path = SCANNER_CACHE_FILE,
    request_delay_seconds: float = HISTORICAL_REQUEST_DELAY_SECONDS,
) -> Dict[str, Any]:
    """Load cached Nifty 100 daily candles or fetch fresh candles from Kite."""
    if not force_refresh:
        cached = _load_cached_scanner_payload(cache_file=cache_file)
        if cached is not None:
            return cached

    constituents = fetch_nifty100_constituents(force_refresh=force_refresh)
    nifty50_symbols = fetch_nifty50_symbols(force_refresh=force_refresh)
    kite = create_kite_client(api_key, access_token=access_token)
    instrument_map = fetch_nse_instrument_map(kite, force_refresh=force_refresh)

    to_date = datetime.now()
    from_date = to_date - timedelta(days=SCANNER_LOOKBACK_CALENDAR_DAYS)

    stocks: List[Dict[str, Any]] = []
    unmapped_count = 0
    failed_count = 0
    fetched_requests = 0

    for stock in constituents:
        token = instrument_map.get(stock.symbol)
        if token is None:
            unmapped_count += 1
            continue

        if fetched_requests > 0 and request_delay_seconds > 0:
            time.sleep(request_delay_seconds)

        try:
            raw_candles = kite.historical_data(
                instrument_token=token,
                from_date=from_date,
                to_date=to_date,
                interval="day",
            )
            fetched_requests += 1
        except TokenException as exc:
            raise KiteAuthError(
                f"Kite session is invalid or expired: {exc}",
                status_code=401,
            ) from exc
        except PermissionException as exc:
            raise KiteAuthError(
                "Your Kite Connect app does not have permission to fetch Historical Data.",
                status_code=403,
            ) from exc
        except (NetworkException, KiteException):
            failed_count += 1
            continue

        normalized_candles = [
            {
                "date": _normalize_date(c["date"]).strftime("%Y-%m-%d"),
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
                "volume": float(c["volume"]),
            }
            for c in raw_candles
        ]

        stocks.append(
            {
                "symbol": stock.symbol,
                "company_name": stock.company,
                "instrument_token": int(token),
                "nifty_50": stock.symbol in nifty50_symbols,
                "nifty_100": True,
                "candles": normalized_candles,
            }
        )

    payload = {
        "metadata": {
            "source": "nifty100",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_stocks": len(stocks),
            "total_constituents": len(constituents),
            "unmapped_count": unmapped_count,
            "failed_count": failed_count,
            "lookback_calendar_days": SCANNER_LOOKBACK_CALENDAR_DAYS,
            "cached": False,
        },
        "stocks": stocks,
    }
    _save_scanner_cache(payload, cache_file=cache_file)
    return payload


def fetch_ohlc_snapshot(
    api_key: str,
    access_token: str,
    symbols: List[str],
) -> Dict[str, Dict[str, Any]]:
    """Fetch Kite OHLC/LTP snapshot for a list of NSE symbols."""
    clean_symbols = [s.strip().upper() for s in symbols if s and s.strip()]
    if not clean_symbols:
        return {}

    instruments = [
        sym if ":" in sym else f"NSE:{sym}" for sym in dict.fromkeys(clean_symbols)
    ]
    kite = create_kite_client(api_key, access_token=access_token)

    try:
        raw_quotes = kite.ohlc(instruments)
    except (TokenException, PermissionException) as exc:
        raise KiteAuthError(
            f"Kite session is invalid or unauthorized: {exc}",
            status_code=401,
        ) from exc
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite OHLC API: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    quotes: Dict[str, Dict[str, Any]] = {}
    for key, val in (raw_quotes or {}).items():
        bare_symbol = key.split(":", 1)[-1].upper()
        quotes[bare_symbol] = {
            "symbol": bare_symbol,
            "instrument_token": val.get("instrument_token"),
            "last_price": val.get("last_price"),
            "ohlc": val.get("ohlc") or {},
        }
    return quotes
