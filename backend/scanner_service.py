"""Nifty 100 SMA crossover scanner backed by Nifty Indices CSV and Kite Connect."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import StringIO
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

NIFTY100_CSV_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv"
CACHE_TTL_SECONDS = 3600
HISTORICAL_REQUEST_DELAY_SECONDS = 0.35

_constituents_cache: tuple[float, List["NiftyConstituent"]] | None = None
_instruments_cache: tuple[float, Dict[str, int]] | None = None


@dataclass(frozen=True)
class NiftyConstituent:
    """Single stock entry from the official Nifty 100 constituents CSV."""

    symbol: str
    company: str
    industry: str = ""
    isin: str = ""


def parse_nifty100_csv(csv_text: str) -> List[NiftyConstituent]:
    """Parse Nifty Indices CSV content into a deduplicated list of constituents."""
    reader = csv.DictReader(StringIO(csv_text.lstrip("\ufeff")))
    constituents: List[NiftyConstituent] = []
    seen_symbols: set[str] = set()

    for raw_row in reader:
        row = {
            (k.strip() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
        }
        symbol = row.get("Symbol", "").upper()
        company = row.get("Company Name", "")
        series = row.get("Series", "").upper()

        if not symbol or symbol.startswith("DUMMY") or series.startswith("DUMMY"):
            continue
        if symbol in seen_symbols:
            continue

        seen_symbols.add(symbol)
        constituents.append(
            NiftyConstituent(
                symbol=symbol,
                company=company or symbol,
                industry=row.get("Industry", ""),
                isin=row.get("ISIN Code", ""),
            )
        )

    return constituents


def fetch_nifty100_constituents(
    force_refresh: bool = False,
) -> List[NiftyConstituent]:
    """Fetch and cache Nifty 100 constituents from the official Nifty Indices CSV."""
    global _constituents_cache
    now = time.monotonic()

    if (
        not force_refresh
        and _constituents_cache is not None
        and (now - _constituents_cache[0]) < CACHE_TTL_SECONDS
    ):
        return _constituents_cache[1]

    try:
        response = requests.get(
            NIFTY100_CSV_URL,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 100.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "text/csv,application/csv,text/plain,*/*",
            },
            timeout=15,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise KiteAuthError(
            f"Failed to download Nifty 100 CSV from Nifty Indices: {exc}",
            status_code=502,
        ) from exc

    constituents = parse_nifty100_csv(response.text)
    if not constituents:
        raise KiteAuthError(
            "Nifty 100 CSV returned no valid constituent symbols.",
            status_code=502,
        )

    _constituents_cache = (now, constituents)
    return constituents


def build_nse_instrument_map(instruments: List[Dict[str, Any]]) -> Dict[str, int]:
    """Map NSE equity trading symbols to Kite instrument tokens."""
    token_map: Dict[str, int] = {}

    for inst in instruments:
        symbol = str(inst.get("tradingsymbol") or "").strip().upper()
        token = inst.get("instrument_token")
        if not symbol or token is None:
            continue

        segment = str(inst.get("segment") or "").strip().upper()
        instrument_type = str(inst.get("instrument_type") or "").strip().upper()

        # Prefer NSE equity records when metadata is available, otherwise accept symbol.
        is_nse_eq = (not segment or segment == "NSE") and (
            not instrument_type or instrument_type == "EQ"
        )
        if is_nse_eq or symbol not in token_map:
            token_map[symbol] = int(token)

    return token_map


def fetch_nse_instrument_map(
    kite: Any,
    force_refresh: bool = False,
) -> Dict[str, int]:
    """Fetch and cache the Kite NSE instrument token map."""
    global _instruments_cache
    now = time.monotonic()

    if (
        not force_refresh
        and _instruments_cache is not None
        and (now - _instruments_cache[0]) < CACHE_TTL_SECONDS
    ):
        return _instruments_cache[1]

    try:
        instruments = kite.instruments("NSE")
    except (TokenException, PermissionException) as exc:
        raise KiteAuthError(
            f"Kite session is invalid or unauthorized: {exc}",
            status_code=401,
        ) from exc
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite instruments API: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    token_map = build_nse_instrument_map(instruments)
    _instruments_cache = (now, token_map)
    return token_map


def _normalize_date(value: Any) -> datetime:
    """Convert a candle date value into a naive datetime for sorting/formatting."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day"):
        return datetime(value.year, value.month, value.day)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=None)


def calculate_sma_series(closes: List[float], period: int) -> List[Optional[float]]:
    """Compute rolling simple moving averages; returns None until `period` bars exist."""
    if period < 1:
        raise ValueError("SMA period must be at least 1.")

    result: List[Optional[float]] = [None] * len(closes)
    if len(closes) < period:
        return result

    window_sum = sum(closes[:period])
    result[period - 1] = window_sum / period

    for idx in range(period, len(closes)):
        window_sum += closes[idx] - closes[idx - period]
        result[idx] = window_sum / period

    return result


def detect_latest_crossover(
    candles: List[Dict[str, Any]],
    short_sma: int,
    long_sma: int,
    lookback_days: int,
    reference_now: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Find the most recent SMA crossover within `lookback_days` for one stock."""
    if len(candles) <= long_sma:
        return None

    ordered = sorted(candles, key=lambda c: _normalize_date(c["date"]))
    dates = [_normalize_date(c["date"]) for c in ordered]
    closes = [float(c["close"]) for c in ordered]

    short_series = calculate_sma_series(closes, short_sma)
    long_series = calculate_sma_series(closes, long_sma)

    cutoff = (reference_now or datetime.now()).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=lookback_days)

    latest_signal: Optional[Dict[str, Any]] = None

    for idx in range(long_sma, len(ordered)):
        prev_short = short_series[idx - 1]
        prev_long = long_series[idx - 1]
        curr_short = short_series[idx]
        curr_long = long_series[idx]

        if (
            prev_short is None
            or prev_long is None
            or curr_short is None
            or curr_long is None
        ):
            continue

        crossover_type: Optional[str] = None
        if prev_short <= prev_long and curr_short > curr_long:
            crossover_type = "Bullish"
        elif prev_short >= prev_long and curr_short < curr_long:
            crossover_type = "Bearish"

        if crossover_type and dates[idx] >= cutoff:
            latest_signal = {
                "crossover_type": crossover_type,
                "crossover_date": dates[idx].strftime("%Y-%m-%d"),
            }

    if latest_signal is None:
        return None

    final_short = short_series[-1]
    final_long = long_series[-1]
    if final_short is None or final_long is None:
        return None

    return {
        "crossover_type": latest_signal["crossover_type"],
        "crossover_date": latest_signal["crossover_date"],
        "close": round(closes[-1], 2),
        "sma_short": round(final_short, 2),
        "sma_long": round(final_long, 2),
    }


def scan_nifty100_sma_crossovers(
    api_key: str,
    access_token: str,
    short_sma: int = 6,
    long_sma: int = 30,
    lookback_days: int = 90,
    max_stocks: int = 25,
    request_delay_seconds: float = HISTORICAL_REQUEST_DELAY_SECONDS,
) -> Dict[str, Any]:
    """Scan Nifty 100 NSE equities for SMA crossovers ranked by most recent date."""
    if short_sma < 1 or long_sma < 2 or short_sma >= long_sma:
        raise KiteAuthError(
            "Short SMA must be at least 1 and strictly less than Long SMA.",
            status_code=400,
        )

    constituents = fetch_nifty100_constituents()
    kite = create_kite_client(api_key, access_token=access_token)
    instrument_map = fetch_nse_instrument_map(kite)

    selected = constituents[:max_stocks]
    to_date = datetime.now()
    # Fetch extra history prior to the lookback window so Long SMA is warmed up on day 1.
    warmup_calendar_days = max(long_sma * 2 + 15, 45)
    from_date = to_date - timedelta(days=lookback_days + warmup_calendar_days)

    raw_signals: List[Dict[str, Any]] = []
    unmapped_symbols: List[str] = []
    failed_symbols: List[str] = []
    scanned_count = 0

    for idx, stock in enumerate(selected):
        token = instrument_map.get(stock.symbol)
        if token is None:
            unmapped_symbols.append(stock.symbol)
            continue

        if idx > 0 and request_delay_seconds > 0:
            time.sleep(request_delay_seconds)

        try:
            candles = kite.historical_data(
                instrument_token=token,
                from_date=from_date,
                to_date=to_date,
                interval="day",
            )
            scanned_count += 1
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
            failed_symbols.append(stock.symbol)
            continue

        signal = detect_latest_crossover(
            candles=candles,
            short_sma=short_sma,
            long_sma=long_sma,
            lookback_days=lookback_days,
            reference_now=to_date,
        )
        if signal:
            raw_signals.append(
                {
                    "ticker": stock.symbol,
                    "company": stock.company,
                    **signal,
                }
            )

    raw_signals.sort(
        key=lambda item: (
            item["crossover_date"],
            abs(item["sma_short"] - item["sma_long"]) / item["sma_long"]
            if item["sma_long"]
            else 0.0,
        ),
        reverse=True,
    )

    ranked_signals = [
        {"rank": idx + 1, **item} for idx, item in enumerate(raw_signals)
    ]

    return {
        "signals": ranked_signals,
        "short_sma": short_sma,
        "long_sma": long_sma,
        "lookback_days": lookback_days,
        "max_stocks": max_stocks,
        "scanned_count": scanned_count,
        "total_constituents": len(constituents),
        "unmapped_count": len(unmapped_symbols),
        "failed_count": len(failed_symbols),
    }
