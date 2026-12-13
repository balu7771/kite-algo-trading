"""Read-only Kite account state checks and confirmed single-leg BUY GTT placement."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import threading
from typing import Any, Dict, List, Optional

from kiteconnect.exceptions import (
    KiteException,
    NetworkException,
    PermissionException,
    TokenException,
)

from backend.kite_service import KiteAuthError, create_kite_client
from backend.scanner_service import CACHE_TTL_SECONDS

DEFAULT_TICK_SIZE = Decimal("0.05")
STOPLOSS_FACTOR = Decimal("0.95")

_symbol_locks_guard = threading.Lock()
_symbol_locks: Dict[str, threading.Lock] = {}
_tick_size_cache: tuple[float, Dict[str, Decimal]] | None = None


def _get_symbol_lock(symbol: str) -> threading.Lock:
    """Return a per-symbol reentrant-safe lock to serialize state checks + placement."""
    key = symbol.upper()
    with _symbol_locks_guard:
        if key not in _symbol_locks:
            _symbol_locks[key] = threading.Lock()
        return _symbol_locks[key]


def _to_decimal(value: Any) -> Optional[Decimal]:
    """Convert numeric input safely to Decimal, returning None if invalid."""
    if value is None:
        return None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


def round_to_tick(price: Any, tick_size: Decimal) -> Optional[Decimal]:
    """Round a price to the nearest valid multiple of `tick_size` using Decimal."""
    price_dec = _to_decimal(price)
    if price_dec is None or price_dec <= 0 or tick_size <= 0:
        return None
    steps = (price_dec / tick_size).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    rounded = steps * tick_size
    if rounded <= 0:
        return None
    return rounded.normalize() if rounded == rounded.to_integral() else rounded


def is_multiple_of_tick(price_dec: Decimal, tick_size: Decimal) -> bool:
    """Check whether `price_dec` is an exact multiple of `tick_size`."""
    if tick_size <= 0:
        return False
    return (price_dec % tick_size) == Decimal("0")


def fetch_nse_tick_size_map(
    kite: Any,
    force_refresh: bool = False,
) -> Dict[str, Decimal]:
    """Fetch and cache NSE equity tick sizes keyed by tradingsymbol."""
    global _tick_size_cache
    import time

    now = time.monotonic()
    if (
        not force_refresh
        and _tick_size_cache is not None
        and (now - _tick_size_cache[0]) < CACHE_TTL_SECONDS
    ):
        return _tick_size_cache[1]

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

    tick_map: Dict[str, Decimal] = {}
    for inst in instruments or []:
        symbol = str(inst.get("tradingsymbol") or "").strip().upper()
        raw_tick = _to_decimal(inst.get("tick_size"))
        if not symbol or raw_tick is None or raw_tick <= 0:
            continue
        segment = str(inst.get("segment") or "").strip().upper()
        inst_type = str(inst.get("instrument_type") or "").strip().upper()
        is_nse_eq = (not segment or segment == "NSE") and (
            not inst_type or inst_type == "EQ"
        )
        if is_nse_eq or symbol not in tick_map:
            tick_map[symbol] = raw_tick

    _tick_size_cache = (now, tick_map)
    return tick_map


def _fetch_account_snapshot(kite: Any) -> Dict[str, Any]:
    """Read live Kite GTTs, day orders, net positions, and holdings."""
    try:
        gtts = kite.get_gtts() or []
        orders = kite.orders() or []
        positions = kite.positions() or {}
        holdings = kite.holdings() or []
    except (TokenException, PermissionException) as exc:
        raise KiteAuthError(
            f"Kite session is invalid or expired: {exc}",
            status_code=401,
        ) from exc
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite account APIs: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    return {
        "gtts": gtts,
        "orders": orders,
        "positions": positions,
        "holdings": holdings,
    }


def _is_today_order(order: Dict[str, Any]) -> bool:
    """Verify whether an order belongs to the current calendar day when timestamp exists."""
    ts = order.get("order_timestamp") or order.get("exchange_timestamp")
    if ts is None:
        return True
    if isinstance(ts, datetime):
        return ts.date() == datetime.now().date()
    ts_str = str(ts).strip()
    if len(ts_str) >= 10:
        return ts_str[:10] == datetime.now().strftime("%Y-%m-%d")
    return True


def _inspect_symbol_account_state(
    symbol: str,
    rounded_buy: Optional[Decimal],
    tick_size: Decimal,
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    """Extract active GTTs, current-day BUY orders, and position/holding qty."""
    sym = symbol.upper()
    active_buy_trigger_id: Optional[str] = None
    active_stoploss_trigger_id: Optional[str] = None
    matching_buy_trigger = False

    for gtt in snapshot.get("gtts", []):
        status = str(gtt.get("status") or "").strip().lower()
        if status != "active":
            continue
        condition = gtt.get("condition") or {}
        cond_symbol = str(condition.get("tradingsymbol") or "").strip().upper()
        cond_exchange = str(condition.get("exchange") or "NSE").strip().upper()
        if cond_symbol != sym or cond_exchange != "NSE":
            continue

        trigger_id = str(gtt.get("id") or gtt.get("trigger_id") or "").strip() or None
        gtt_orders = gtt.get("orders") or []
        tx_types = {
            str(o.get("transaction_type") or "").strip().upper()
            for o in gtt_orders
        }

        if "BUY" in tx_types and active_buy_trigger_id is None:
            active_buy_trigger_id = trigger_id

        if "SELL" in tx_types and active_stoploss_trigger_id is None:
            active_stoploss_trigger_id = trigger_id

        if rounded_buy is not None:
            for trig in condition.get("trigger_values") or []:
                trig_dec = _to_decimal(trig)
                if trig_dec is not None and abs(trig_dec - rounded_buy) < tick_size:
                    matching_buy_trigger = True

    day_buy_order_id: Optional[str] = None
    day_buy_order_status: Optional[str] = None
    delivery_products = {"CNC", "NRML", "MTF", "DELIVERY"}

    for order in snapshot.get("orders", []):
        if not _is_today_order(order):
            continue
        ord_symbol = str(order.get("tradingsymbol") or "").strip().upper()
        ord_exchange = str(order.get("exchange") or "").strip().upper()
        ord_tx = str(order.get("transaction_type") or "").strip().upper()
        ord_product = str(order.get("product") or "").strip().upper()
        ord_status = str(order.get("status") or "").strip().upper()

        if (
            ord_symbol == sym
            and ord_exchange == "NSE"
            and ord_tx == "BUY"
            and ord_product in delivery_products
            and ord_status not in {"CANCELLED", "REJECTED", "CANCELLED AMO"}
        ):
            day_buy_order_id = str(order.get("order_id") or "")
            day_buy_order_status = str(order.get("status") or "")
            break

    pos_qty = 0
    positions_data = snapshot.get("positions") or {}
    net_positions = (
        positions_data.get("net", [])
        if isinstance(positions_data, dict)
        else positions_data
    )
    for pos in net_positions or []:
        p_symbol = str(pos.get("tradingsymbol") or "").strip().upper()
        p_exchange = str(pos.get("exchange") or "NSE").strip().upper()
        qty = int(pos.get("quantity") or 0)
        if p_symbol == sym and p_exchange == "NSE" and qty > 0:
            pos_qty += qty

    hold_qty = 0
    for holding in snapshot.get("holdings") or []:
        h_symbol = str(holding.get("tradingsymbol") or "").strip().upper()
        h_exchange = str(holding.get("exchange") or "NSE").strip().upper()
        qty = int(holding.get("quantity") or 0) + int(holding.get("t1_quantity") or 0)
        if h_symbol == sym and h_exchange == "NSE" and qty > 0:
            hold_qty += qty

    position_quantity = pos_qty + hold_qty

    return {
        "active_buy_trigger_id": active_buy_trigger_id,
        "active_stoploss_trigger_id": active_stoploss_trigger_id,
        "matching_buy_trigger": matching_buy_trigger,
        "day_buy_order_id": day_buy_order_id,
        "day_buy_order_status": day_buy_order_status,
        "position_quantity": position_quantity,
    }


def _evaluate_candidate(
    candidate: Dict[str, Any],
    tick_size: Decimal,
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    """Evaluate a single GTT candidate against prices, tick size, and Kite state."""
    symbol = str(candidate.get("symbol") or "").strip().upper()
    quantity = int(candidate.get("quantity") or 1)
    raw_buy = _to_decimal(candidate.get("buy_price"))
    last_price_dec = _to_decimal(candidate.get("last_price"))

    rounded_buy = round_to_tick(raw_buy, tick_size) if raw_buy is not None else None
    rounded_sl = (
        round_to_tick(rounded_buy * STOPLOSS_FACTOR, tick_size)
        if rounded_buy is not None
        else None
    )

    acct = _inspect_symbol_account_state(symbol, rounded_buy, tick_size, snapshot)
    position_quantity = acct["position_quantity"]
    active_buy_trigger_id = acct["active_buy_trigger_id"]
    active_stoploss_trigger_id = acct["active_stoploss_trigger_id"]
    day_buy_order_id = acct["day_buy_order_id"]
    day_buy_order_status = acct["day_buy_order_status"]

    stoploss_status = (
        "already_active" if active_stoploss_trigger_id else "planned_after_buy"
    )
    stoploss_trigger_id = active_stoploss_trigger_id

    base = {
        "symbol": symbol,
        "quantity": quantity,
        "buy_price": float(rounded_buy) if rounded_buy is not None else None,
        "stoploss": float(rounded_sl) if rounded_sl is not None else None,
        "tick_size": float(tick_size),
        "last_price": float(last_price_dec) if last_price_dec is not None else None,
        "position_quantity": position_quantity,
        "active_buy_trigger_id": active_buy_trigger_id,
        "active_stoploss_trigger_id": active_stoploss_trigger_id,
        "day_buy_order_id": day_buy_order_id,
        "day_buy_order_status": day_buy_order_status,
        "buy_trigger_id": active_buy_trigger_id,
        "stoploss_status": stoploss_status,
        "stoploss_trigger_id": stoploss_trigger_id,
    }

    if rounded_buy is None or rounded_sl is None:
        return {
            **base,
            "account_state": "invalid",
            "buy_status": "not_available",
            "stoploss_status": "not_available",
            "message": "Buy price is not available for this row.",
        }

    if not is_multiple_of_tick(rounded_buy, tick_size) or not is_multiple_of_tick(
        rounded_sl, tick_size
    ):
        return {
            **base,
            "account_state": "invalid",
            "buy_status": "failed",
            "message": "Trigger price should be a multiple of tick size.",
        }

    if active_buy_trigger_id or acct["matching_buy_trigger"]:
        return {
            **base,
            "account_state": "already_active",
            "buy_status": "already_active",
            "message": "Skipped: buy GTT already active.",
        }

    if day_buy_order_id:
        return {
            **base,
            "account_state": "day_buy_order_exists",
            "buy_status": "blocked",
            "message": "Skipped: day BUY order already exists.",
        }

    if position_quantity > 0:
        return {
            **base,
            "account_state": "position_exists",
            "buy_status": "blocked",
            "message": f"Skipped: existing position/holding quantity is {position_quantity}.",
        }

    if last_price_dec is None or last_price_dec <= 0:
        return {
            **base,
            "account_state": "waiting",
            "buy_status": "waiting_for_ltp",
            "message": "Waiting for LTP.",
        }

    return {
        **base,
        "account_state": "clear",
        "buy_status": "ready",
        "message": "Ready for buy GTT placement.",
    }


def check_gtt_state(
    api_key: str,
    access_token: str,
    orders: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Read-only state check for generated GTT candidate orders."""
    kite = create_kite_client(api_key, access_token=access_token)
    tick_map = fetch_nse_tick_size_map(kite)
    snapshot = _fetch_account_snapshot(kite)

    results: List[Dict[str, Any]] = []
    for candidate in orders:
        symbol = str(candidate.get("symbol") or "").strip().upper()
        tick_size = tick_map.get(symbol, DEFAULT_TICK_SIZE)
        results.append(_evaluate_candidate(candidate, tick_size, snapshot))
    return results


def place_live_gtt_orders(
    api_key: str,
    access_token: str,
    orders: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Place single-leg CNC BUY GTT orders on Kite after repeating state checks."""
    kite = create_kite_client(api_key, access_token=access_token)
    tick_map = fetch_nse_tick_size_map(kite)

    results: List[Dict[str, Any]] = []
    for candidate in orders:
        symbol = str(candidate.get("symbol") or "").strip().upper()
        tick_size = tick_map.get(symbol, DEFAULT_TICK_SIZE)
        lock = _get_symbol_lock(symbol)

        with lock:
            snapshot = _fetch_account_snapshot(kite)
            evaluated = _evaluate_candidate(candidate, tick_size, snapshot)
            if evaluated["buy_status"] != "ready":
                results.append(evaluated)
                continue

            buy_price = float(evaluated["buy_price"])
            last_price = float(evaluated["last_price"])
            quantity = int(evaluated["quantity"])

            try:
                gtt_resp = kite.place_gtt(
                    trigger_type=kite.GTT_TYPE_SINGLE,
                    tradingsymbol=symbol,
                    exchange="NSE",
                    trigger_values=[buy_price],
                    last_price=last_price,
                    orders=[
                        {
                            "transaction_type": "BUY",
                            "quantity": quantity,
                            "order_type": "LIMIT",
                            "product": "CNC",
                            "price": buy_price,
                        }
                    ],
                )
                trigger_id = str((gtt_resp or {}).get("trigger_id") or "")
                results.append(
                    {
                        **evaluated,
                        "buy_status": "success",
                        "buy_trigger_id": trigger_id or None,
                        "active_buy_trigger_id": trigger_id or None,
                        "stoploss_status": "planned_after_buy",
                        "message": "Buy GTT placed on Kite. Stoploss planned after buy execution.",
                    }
                )
            except (TokenException, PermissionException) as exc:
                raise KiteAuthError(
                    f"Kite session is invalid or unauthorized: {exc}",
                    status_code=401,
                ) from exc
            except KiteException as exc:
                results.append(
                    {
                        **evaluated,
                        "buy_status": "failed",
                        "message": f"Unable to place GTT order: {exc}",
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        **evaluated,
                        "buy_status": "failed",
                        "message": f"Unable to place GTT order: {exc}",
                    }
                )

    return results
