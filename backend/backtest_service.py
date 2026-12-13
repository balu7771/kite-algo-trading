"""Historical 1-year SMA crossover backtester for individual NSE stocks."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from kiteconnect.exceptions import (
    KiteException,
    NetworkException,
    PermissionException,
    TokenException,
)

from backend.kite_service import KiteAuthError, create_kite_client
from backend.scanner_service import (
    _normalize_date,
    calculate_sma_series,
    fetch_nse_instrument_map,
)


def estimate_cnc_buy_charges(buy_value: float) -> float:
    """Estimate Zerodha CNC delivery buy-side statutory charges (₹0 brokerage)."""
    if buy_value <= 0:
        return 0.0
    stt = buy_value * 0.001  # 0.1%
    stamp_duty = buy_value * 0.00015  # 0.015%
    exchange_sebi = buy_value * 0.0000307  # ~NSE txn + SEBI fee
    gst = exchange_sebi * 0.18
    return round(stt + stamp_duty + exchange_sebi + gst, 2)


def estimate_cnc_sell_charges(sell_value: float) -> float:
    """Estimate Zerodha CNC delivery sell-side statutory + DP charges (₹0 brokerage)."""
    if sell_value <= 0:
        return 0.0
    stt = sell_value * 0.001  # 0.1%
    exchange_sebi = sell_value * 0.0000307
    gst_on_txn = exchange_sebi * 0.18
    dp_charge = 15.93  # ~₹13.50 + 18% GST CDSL DP charge per sell day/scrip
    return round(stt + exchange_sebi + gst_on_txn + dp_charge, 2)


def run_sma_backtest_on_candles(
    candles: List[Dict[str, Any]],
    ticker: str,
    short_sma: int = 6,
    long_sma: int = 30,
    lookback_days: int = 365,
    initial_capital: float = 5000.0,
    reference_now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Simulate a long-only CNC SMA crossover strategy over `lookback_days`."""
    if short_sma < 1 or long_sma < 2 or short_sma >= long_sma:
        raise KiteAuthError(
            "Short SMA must be at least 1 and strictly less than Long SMA.",
            status_code=400,
        )

    if len(candles) <= long_sma:
        raise KiteAuthError(
            f"Not enough historical candles for {ticker} to compute SMA {long_sma}.",
            status_code=400,
        )

    ordered = sorted(candles, key=lambda c: _normalize_date(c["date"]))
    dates = [_normalize_date(c["date"]) for c in ordered]
    closes = [float(c["close"]) for c in ordered]

    short_series = calculate_sma_series(closes, short_sma)
    long_series = calculate_sma_series(closes, long_sma)

    cutoff = (reference_now or datetime.now()).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=lookback_days)

    # Start evaluation at the first index inside the lookback window with valid SMAs.
    start_idx = next(
        (
            idx
            for idx in range(long_sma, len(ordered))
            if dates[idx] >= cutoff
            and short_series[idx - 1] is not None
            and long_series[idx - 1] is not None
        ),
        None,
    )

    if start_idx is None:
        raise KiteAuthError(
            f"Insufficient candles in the last {lookback_days} days for {ticker}.",
            status_code=400,
        )

    cash = float(initial_capital)
    shares = 0
    open_entry: Optional[Dict[str, Any]] = None
    trades: List[Dict[str, Any]] = []
    series: List[Dict[str, Any]] = []
    total_charges = 0.0

    peak_equity = float(initial_capital)
    max_drawdown_pct = 0.0
    insufficient_capital_for_share = False

    first_close = closes[start_idx]
    final_close = closes[-1]
    buy_and_hold_return_pct = (
        round(((final_close - first_close) / first_close) * 100.0, 2)
        if first_close > 0
        else 0.0
    )

    for idx in range(start_idx, len(ordered)):
        price = closes[idx]
        date_str = dates[idx].strftime("%Y-%m-%d")
        prev_short = short_series[idx - 1]
        prev_long = long_series[idx - 1]
        curr_short = short_series[idx]
        curr_long = long_series[idx]

        signal_marker: Optional[str] = None

        if (
            prev_short is not None
            and prev_long is not None
            and curr_short is not None
            and curr_long is not None
        ):
            bullish_cross = prev_short <= prev_long and curr_short > curr_long
            bearish_cross = prev_short >= prev_long and curr_short < curr_long

            if bullish_cross and shares == 0:
                max_qty = int(cash // price) if price > 0 else 0
                if max_qty >= 1:
                    buy_value = max_qty * price
                    buy_charges = estimate_cnc_buy_charges(buy_value)
                    while max_qty >= 1 and (buy_value + buy_charges) > cash:
                        max_qty -= 1
                        buy_value = max_qty * price
                        buy_charges = estimate_cnc_buy_charges(buy_value)

                    if max_qty >= 1:
                        cash -= buy_value + buy_charges
                        shares = max_qty
                        total_charges += buy_charges
                        open_entry = {
                            "entry_date": date_str,
                            "entry_price": round(price, 2),
                            "quantity": max_qty,
                            "buy_charges": buy_charges,
                        }
                        signal_marker = "Bullish"
                    else:
                        insufficient_capital_for_share = True
                else:
                    insufficient_capital_for_share = True

            elif bearish_cross and shares > 0 and open_entry is not None:
                sell_value = shares * price
                sell_charges = estimate_cnc_sell_charges(sell_value)
                cash += sell_value - sell_charges
                total_charges += sell_charges

                gross_pnl = (price - open_entry["entry_price"]) * shares
                trade_charges = round(open_entry["buy_charges"] + sell_charges, 2)
                net_pnl = round(gross_pnl - trade_charges, 2)
                cost_basis = open_entry["entry_price"] * shares + open_entry["buy_charges"]
                return_pct = round((net_pnl / cost_basis) * 100.0, 2) if cost_basis > 0 else 0.0

                trades.append(
                    {
                        "entry_date": open_entry["entry_date"],
                        "entry_price": open_entry["entry_price"],
                        "exit_date": date_str,
                        "exit_price": round(price, 2),
                        "quantity": shares,
                        "gross_pnl": round(gross_pnl, 2),
                        "charges": trade_charges,
                        "net_pnl": net_pnl,
                        "return_pct": return_pct,
                        "status": "Closed",
                    }
                )
                shares = 0
                open_entry = None
                signal_marker = "Bearish"

        equity = cash + (shares * price)
        if equity > peak_equity:
            peak_equity = equity
        if peak_equity > 0:
            dd_pct = ((peak_equity - equity) / peak_equity) * 100.0
            if dd_pct > max_drawdown_pct:
                max_drawdown_pct = dd_pct

        series.append(
            {
                "date": date_str,
                "close": round(price, 2),
                "sma_short": round(curr_short, 2) if curr_short is not None else None,
                "sma_long": round(curr_long, 2) if curr_long is not None else None,
                "equity": round(equity, 2),
                "signal": signal_marker,
            }
        )

    # Mark any still-open position to market on the latest candle without closing cash.
    if shares > 0 and open_entry is not None:
        mtm_value = shares * final_close
        est_exit_charges = estimate_cnc_sell_charges(mtm_value)
        gross_pnl = (final_close - open_entry["entry_price"]) * shares
        trade_charges = round(open_entry["buy_charges"] + est_exit_charges, 2)
        net_pnl = round(gross_pnl - trade_charges, 2)
        cost_basis = open_entry["entry_price"] * shares + open_entry["buy_charges"]
        return_pct = round((net_pnl / cost_basis) * 100.0, 2) if cost_basis > 0 else 0.0

        trades.append(
            {
                "entry_date": open_entry["entry_date"],
                "entry_price": open_entry["entry_price"],
                "exit_date": dates[-1].strftime("%Y-%m-%d"),
                "exit_price": round(final_close, 2),
                "quantity": shares,
                "gross_pnl": round(gross_pnl, 2),
                "charges": trade_charges,
                "net_pnl": net_pnl,
                "return_pct": return_pct,
                "status": "Open (MTM)",
            }
        )
        final_equity = round(cash + mtm_value - est_exit_charges, 2)
        total_charges_display = round(total_charges + est_exit_charges, 2)
    else:
        final_equity = round(cash, 2)
        total_charges_display = round(total_charges, 2)

    net_pnl_total = round(final_equity - initial_capital, 2)
    total_return_pct = (
        round((net_pnl_total / initial_capital) * 100.0, 2)
        if initial_capital > 0
        else 0.0
    )

    winning_trades = sum(1 for t in trades if t["net_pnl"] > 0)
    win_rate_pct = (
        round((winning_trades / len(trades)) * 100.0, 1) if trades else 0.0
    )

    return {
        "ticker": ticker.upper(),
        "short_sma": short_sma,
        "long_sma": long_sma,
        "lookback_days": lookback_days,
        "initial_capital": round(initial_capital, 2),
        "final_equity": final_equity,
        "net_pnl": net_pnl_total,
        "total_return_pct": total_return_pct,
        "buy_and_hold_return_pct": buy_and_hold_return_pct,
        "total_trades": len(trades),
        "winning_trades": winning_trades,
        "win_rate_pct": win_rate_pct,
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "total_charges": total_charges_display,
        "insufficient_capital": insufficient_capital_for_share and len(trades) == 0,
        "trades": list(reversed(trades)),  # Most recent trade first
        "series": series,
    }


def backtest_stock_sma(
    api_key: str,
    access_token: str,
    ticker: str,
    short_sma: int = 6,
    long_sma: int = 30,
    lookback_days: int = 365,
    initial_capital: float = 5000.0,
) -> Dict[str, Any]:
    """Fetch Kite historical candles for `ticker` and run the 1-year SMA backtest."""
    clean_ticker = ticker.strip().upper()
    kite = create_kite_client(api_key, access_token=access_token)
    instrument_map = fetch_nse_instrument_map(kite)
    token = instrument_map.get(clean_ticker)

    if token is None:
        raise KiteAuthError(
            f"Could not find an NSE equity instrument token for '{clean_ticker}'.",
            status_code=404,
        )

    to_date = datetime.now()
    warmup_calendar_days = max(long_sma * 2 + 20, 60)
    from_date = to_date - timedelta(days=lookback_days + warmup_calendar_days)

    try:
        candles = kite.historical_data(
            instrument_token=token,
            from_date=from_date,
            to_date=to_date,
            interval="day",
        )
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
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite historical API: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    return run_sma_backtest_on_candles(
        candles=candles,
        ticker=clean_ticker,
        short_sma=short_sma,
        long_sma=long_sma,
        lookback_days=lookback_days,
        initial_capital=initial_capital,
        reference_now=to_date,
    )
