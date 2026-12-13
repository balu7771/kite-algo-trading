import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  Play,
  X,
} from "lucide-react";
import { runStockBacktest } from "../api/client";

function formatInr(value) {
  const num = Number(value || 0);
  const abs = Math.abs(num).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  if (num > 0) return `+₹${abs}`;
  if (num < 0) return `-₹${abs}`;
  return `₹${abs}`;
}

function PriceSmaChart({ series, shortSma, longSma }) {
  const chart = useMemo(() => {
    if (!series || series.length < 2) return null;

    const width = 620;
    const height = 220;
    const padLeft = 56;
    const padRight = 14;
    const padTop = 16;
    const padBottom = 26;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    const values = [];
    series.forEach((p) => {
      values.push(p.close);
      if (p.sma_short != null) values.push(p.sma_short);
      if (p.sma_long != null) values.push(p.sma_long);
    });

    const minVal = Math.min(...values);
    const maxVal = Math.max(...values);
    const range = maxVal - minVal || 1;
    const yMin = minVal - range * 0.06;
    const yMax = maxVal + range * 0.06;

    const xAt = (idx) =>
      padLeft + (idx / Math.max(series.length - 1, 1)) * plotW;
    const yAt = (val) =>
      padTop + (1 - (val - yMin) / (yMax - yMin)) * plotH;

    const buildPath = (getter) => {
      let path = "";
      series.forEach((point, idx) => {
        const val = getter(point);
        if (val == null) return;
        const cmd = path === "" ? "M" : "L";
        path += `${cmd}${xAt(idx).toFixed(1)},${yAt(val).toFixed(1)} `;
      });
      return path.trim();
    };

    const markers = series
      .map((point, idx) =>
        point.signal
          ? {
              idx,
              x: xAt(idx),
              y: yAt(point.close),
              signal: point.signal,
              date: point.date,
              close: point.close,
            }
          : null
      )
      .filter(Boolean);

    return {
      width,
      height,
      padLeft,
      padRight,
      padTop,
      padBottom,
      minLabel: yMin.toFixed(0),
      midLabel: ((yMin + yMax) / 2).toFixed(0),
      maxLabel: yMax.toFixed(0),
      firstDate: series[0].date,
      lastDate: series[series.length - 1].date,
      closePath: buildPath((p) => p.close),
      shortPath: buildPath((p) => p.sma_short),
      longPath: buildPath((p) => p.sma_long),
      markers,
    };
  }, [series]);

  if (!chart) return null;

  return (
    <div className="drawer-chart-card">
      <div className="chart-legend">
        <span className="legend-item">
          <span className="legend-dot legend-close" />
          Close
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-short" />
          SMA {shortSma}
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-long" />
          SMA {longSma}
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-buy" />
          Bullish Entry
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-sell" />
          Bearish Exit
        </span>
      </div>

      <svg
        viewBox={`0 0 ${chart.width} ${chart.height}`}
        className="backtest-svg"
        role="img"
        aria-label={`Price and SMA ${shortSma}/${longSma} chart`}
      >
        {[0, 0.5, 1].map((ratio) => {
          const y =
            chart.padTop +
            ratio * (chart.height - chart.padTop - chart.padBottom);
          const label =
            ratio === 0
              ? chart.maxLabel
              : ratio === 0.5
              ? chart.midLabel
              : chart.minLabel;
          return (
            <g key={ratio}>
              <line
                x1={chart.padLeft}
                y1={y}
                x2={chart.width - chart.padRight}
                y2={y}
                stroke="rgba(148, 163, 184, 0.14)"
                strokeDasharray="3 3"
              />
              <text
                x={chart.padLeft - 8}
                y={y + 4}
                textAnchor="end"
                fill="#64748b"
                fontSize="10"
                fontFamily="monospace"
              >
                ₹{label}
              </text>
            </g>
          );
        })}

        <path
          d={chart.longPath}
          fill="none"
          stroke="#f59e0b"
          strokeWidth="1.6"
          opacity="0.9"
        />
        <path
          d={chart.shortPath}
          fill="none"
          stroke="#38bdf8"
          strokeWidth="1.7"
          opacity="0.95"
        />
        <path
          d={chart.closePath}
          fill="none"
          stroke="#e2e8f0"
          strokeWidth="1.5"
        />

        {chart.markers.map((m) => (
          <circle
            key={`${m.date}-${m.signal}`}
            cx={m.x}
            cy={m.y}
            r="4.5"
            fill={m.signal === "Bullish" ? "#22c55e" : "#ef4444"}
            stroke="#0b0f17"
            strokeWidth="1.5"
          >
            <title>
              {m.signal} on {m.date} @ ₹{m.close.toFixed(2)}
            </title>
          </circle>
        ))}

        <text
          x={chart.padLeft}
          y={chart.height - 6}
          fill="#64748b"
          fontSize="10"
          fontFamily="monospace"
        >
          {chart.firstDate}
        </text>
        <text
          x={chart.width - chart.padRight}
          y={chart.height - 6}
          textAnchor="end"
          fill="#64748b"
          fontSize="10"
          fontFamily="monospace"
        >
          {chart.lastDate}
        </text>
      </svg>
    </div>
  );
}

export default function BacktestDrawer({
  stock,
  shortSma,
  longSma,
  onClose,
  onSessionExpired,
}) {
  const [capital, setCapital] = useState(5000);
  const [lookbackDays, setLookbackDays] = useState(365);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);

  const executeBacktest = useCallback(
    async (ticker, cap, days) => {
      if (!ticker) return;
      setLoading(true);
      setError("");
      try {
        const res = await runStockBacktest({
          ticker,
          shortSma,
          longSma,
          lookbackDays: days,
          capital: cap,
        });
        setData(res);
      } catch (err) {
        if (err.status === 401) {
          onSessionExpired("Your Kite session expired. Please log in again.");
          return;
        }
        setError(err.message || "Unable to run backtest.");
      } finally {
        setLoading(false);
      }
    },
    [shortSma, longSma, onSessionExpired]
  );

  useEffect(() => {
    if (!stock?.ticker) return;
    executeBacktest(stock.ticker, 5000, 365);
    setCapital(5000);
    setLookbackDays(365);
  }, [stock, executeBacktest]);

  useEffect(() => {
    if (!stock) return;
    function onKeyDown(e) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [stock, onClose]);

  if (!stock) return null;

  function handleRerun(event) {
    event.preventDefault();
    const capVal = Number(capital);
    if (!Number.isFinite(capVal) || capVal < 500) {
      setError("Simulation capital must be at least ₹500.");
      return;
    }
    executeBacktest(stock.ticker, capVal, Number(lookbackDays));
  }

  return (
    <div
      className="drawer-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        className="drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-label={`${stock.ticker} Backtest`}
      >
        <div className="drawer-header">
          <div>
            <div className="drawer-title-row">
              <BarChart3 size={18} className="drawer-icon" />
              <h3 className="drawer-title">{stock.ticker} Backtest</h3>
              <span className="chip chip-accent">
                SMA {shortSma} / {longSma}
              </span>
            </div>
            <p className="drawer-subtitle">{stock.company}</p>
          </div>

          <button
            type="button"
            className="icon-toggle-btn drawer-close-btn"
            onClick={onClose}
            aria-label="Close backtest drawer"
          >
            <X size={20} />
          </button>
        </div>

        <form className="drawer-controls" onSubmit={handleRerun}>
          <div className="field-group">
            <label className="field-label" htmlFor="bt-capital">
              Capital (₹)
            </label>
            <input
              id="bt-capital"
              type="number"
              min={500}
              max={10000000}
              step={500}
              className="text-input"
              value={capital}
              onChange={(e) => setCapital(e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="bt-period">
              Lookback Period
            </label>
            <select
              id="bt-period"
              className="text-input"
              value={lookbackDays}
              onChange={(e) => setLookbackDays(Number(e.target.value))}
              disabled={loading}
            >
              <option value={180}>6 Months (180d)</option>
              <option value={365}>1 Year (365d)</option>
              <option value={730}>2 Years (730d)</option>
            </select>
          </div>

          <button
            type="submit"
            className="btn btn-primary drawer-run-btn"
            disabled={loading}
          >
            <Play size={15} />
            <span>{loading ? "Running..." : "Re-run"}</span>
          </button>
        </form>

        <div className="drawer-body">
          {error && (
            <div className="alert alert-error" role="alert">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{error}</span>
            </div>
          )}

          {loading && !data && (
            <div className="drawer-loading">
              <span className="spinner" aria-hidden="true" />
              <span>Simulating {stock.ticker} historical crossovers...</span>
            </div>
          )}

          {data && (
            <>
              {data.insufficient_capital && (
                <div className="alert alert-info" role="status">
                  <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>
                    1 share of {data.ticker} costs more than ₹{data.initial_capital}, so 0
                    trades could run. Increase simulation capital above to test this stock.
                  </span>
                </div>
              )}

              <div className="drawer-kpi-grid">
                <div className="drawer-kpi">
                  <span className="kpi-label">Net P&amp;L (after fees)</span>
                  <span
                    className={`kpi-value ${
                      data.net_pnl > 0
                        ? "text-green"
                        : data.net_pnl < 0
                        ? "text-red"
                        : ""
                    }`}
                  >
                    {formatInr(data.net_pnl)}
                  </span>
                  <span className="kpi-meta">
                    Return: {data.total_return_pct >= 0 ? "+" : ""}
                    {data.total_return_pct}% • Buy &amp; Hold:{" "}
                    {data.buy_and_hold_return_pct >= 0 ? "+" : ""}
                    {data.buy_and_hold_return_pct}%
                  </span>
                </div>

                <div className="drawer-kpi">
                  <span className="kpi-label">Win Rate</span>
                  <span className="kpi-value">{data.win_rate_pct}%</span>
                  <span className="kpi-meta">
                    {data.winning_trades} / {data.total_trades} trades profitable
                  </span>
                </div>

                <div className="drawer-kpi">
                  <span className="kpi-label">Max Drawdown</span>
                  <span className="kpi-value text-amber">
                    -{data.max_drawdown_pct}%
                  </span>
                  <span className="kpi-meta">Worst peak-to-trough drop</span>
                </div>

                <div className="drawer-kpi">
                  <span className="kpi-label">Est. CNC Charges</span>
                  <span className="kpi-value">
                    ₹{data.total_charges.toFixed(2)}
                  </span>
                  <span className="kpi-meta">
                    Ending equity: ₹{data.final_equity.toFixed(2)}
                  </span>
                </div>
              </div>

              <PriceSmaChart
                series={data.series}
                shortSma={data.short_sma}
                longSma={data.long_sma}
              />

              <div className="drawer-trades-section">
                <h4 className="drawer-section-title">
                  Simulated Trades ({data.trades.length})
                </h4>

                {data.trades.length === 0 ? (
                  <p className="empty-state">
                    No completed or open crossover trades triggered in this window.
                  </p>
                ) : (
                  <div className="table-scroll">
                    <table className="signals-table trades-table">
                      <thead>
                        <tr>
                          <th>Entry</th>
                          <th>Exit</th>
                          <th className="num-col">Qty</th>
                          <th className="num-col">Fees</th>
                          <th className="num-col">Net P&amp;L</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.trades.map((trade) => (
                          <tr key={`${trade.entry_date}-${trade.exit_date}`}>
                            <td className="mono-cell">
                              <div>{trade.entry_date}</div>
                              <div className="trade-subprice">
                                @ ₹{trade.entry_price.toFixed(2)}
                              </div>
                            </td>
                            <td className="mono-cell">
                              <div>{trade.exit_date}</div>
                              <div className="trade-subprice">
                                @ ₹{trade.exit_price.toFixed(2)}
                              </div>
                            </td>
                            <td className="num-col mono-cell">{trade.quantity}</td>
                            <td className="num-col mono-cell">
                              ₹{trade.charges.toFixed(2)}
                            </td>
                            <td
                              className={`num-col mono-cell ${
                                trade.net_pnl > 0
                                  ? "text-green"
                                  : trade.net_pnl < 0
                                  ? "text-red"
                                  : ""
                              }`}
                            >
                              <div>{formatInr(trade.net_pnl)}</div>
                              <div className="trade-subprice">
                                ({trade.return_pct >= 0 ? "+" : ""}
                                {trade.return_pct}%)
                              </div>
                            </td>
                            <td>
                              <span className="status-chip">{trade.status}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <p className="drawer-disclaimer">
                Long-only CNC simulation buys max whole shares on Bullish crossover close
                and exits on Bearish crossover close using estimated Zerodha statutory + DP
                charges. Historical backtests do not guarantee future profits.
              </p>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
