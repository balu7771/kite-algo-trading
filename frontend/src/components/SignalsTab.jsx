import { useMemo, useState } from "react";
import {
  AlertCircle,
  Play,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { generateSmaSignals } from "../api/client";
import BacktestDrawer from "./BacktestDrawer";

export default function SignalsTab({ onSessionExpired }) {
  const [shortSma, setShortSma] = useState(6);
  const [longSma, setLongSma] = useState(30);
  const [lookbackDays, setLookbackDays] = useState(90);
  const [maxStocks, setMaxStocks] = useState(25);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [filterType, setFilterType] = useState("All");
  const [selectedStock, setSelectedStock] = useState(null);

  async function handleGenerate(event) {
    event.preventDefault();
    setError("");

    const shortVal = Number(shortSma);
    const longVal = Number(longSma);
    const lookbackVal = Number(lookbackDays);
    const maxVal = Number(maxStocks);

    if (!Number.isInteger(shortVal) || shortVal < 1) {
      setError("Short SMA must be at least 1.");
      return;
    }
    if (!Number.isInteger(longVal) || longVal <= shortVal) {
      setError("Long SMA must be greater than Short SMA.");
      return;
    }
    if (!Number.isInteger(lookbackVal) || lookbackVal < 5 || lookbackVal > 365) {
      setError("Lookback Days must be between 5 and 365.");
      return;
    }
    if (!Number.isInteger(maxVal) || maxVal < 1 || maxVal > 100) {
      setError("Max Stocks must be between 1 and 100.");
      return;
    }

    setLoading(true);
    try {
      const data = await generateSmaSignals({
        shortSma: shortVal,
        longSma: longVal,
        lookbackDays: lookbackVal,
        maxStocks: maxVal,
      });
      setResult(data);
      setFilterType("All");
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired("Your Kite session expired. Please log in again.");
        return;
      }
      setError(err.message || "Failed to generate Nifty 100 SMA signals.");
    } finally {
      setLoading(false);
    }
  }

  const filteredSignals = useMemo(() => {
    if (!result?.signals) return [];
    if (filterType === "All") return result.signals;
    return result.signals.filter((item) => item.crossover_type === filterType);
  }, [result, filterType]);

  const counts = useMemo(() => {
    const items = result?.signals || [];
    const bullish = items.filter((item) => item.crossover_type === "Bullish").length;
    const bearish = items.filter((item) => item.crossover_type === "Bearish").length;
    return { total: items.length, bullish, bearish };
  }, [result]);

  const displayShortSma = result?.short_sma ?? shortSma;
  const displayLongSma = result?.long_sma ?? longSma;

  return (
    <section aria-label="Nifty 100 SMA Crossover Signals">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Nifty 100 SMA Crossover Scanner</h2>
          <p className="panel-subtitle">
            Loads Nifty 100 symbols from Nifty Indices, maps NSE instrument tokens,
            and ranks stocks by the most recent daily SMA crossover.
          </p>
        </div>
      </div>

      <form className="card scanner-form-card" onSubmit={handleGenerate}>
        <div className="scanner-inputs-grid">
          <div className="field-group">
            <label className="field-label" htmlFor="short-sma">
              Short SMA
            </label>
            <input
              id="short-sma"
              type="number"
              min={1}
              max={100}
              className="text-input"
              value={shortSma}
              onChange={(e) => setShortSma(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="long-sma">
              Long SMA
            </label>
            <input
              id="long-sma"
              type="number"
              min={2}
              max={250}
              className="text-input"
              value={longSma}
              onChange={(e) => setLongSma(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="lookback-days">
              Lookback Days
            </label>
            <input
              id="lookback-days"
              type="number"
              min={5}
              max={365}
              className="text-input"
              value={lookbackDays}
              onChange={(e) => setLookbackDays(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="max-stocks">
              Max Stocks
            </label>
            <input
              id="max-stocks"
              type="number"
              min={1}
              max={100}
              className="text-input"
              value={maxStocks}
              onChange={(e) => setMaxStocks(e.target.value)}
              disabled={loading}
              required
            />
          </div>
        </div>

        <div className="scanner-form-footer">
          <span className="scanner-hint">
            Kite historical API allows ~3 requests/sec, so scanning 25 stocks takes ~9s
            and 100 stocks takes ~35s.
          </span>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? (
              <>
                <span className="spinner spinner-sm" aria-hidden="true" />
                <span>Scanning Nifty 100...</span>
              </>
            ) : (
              <>
                <Play size={16} />
                <span>Generate Signals</span>
              </>
            )}
          </button>
        </div>
      </form>

      {error && (
        <div className="alert alert-error" role="alert" style={{ marginTop: 18 }}>
          <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {!result && !loading && !error && (
        <div className="card scanner-empty" style={{ marginTop: 18 }}>
          <p className="panel-subtitle">
            Set your SMA periods, lookback window, and stock limit above, then click{" "}
            <strong>Generate Signals</strong> to find recent bullish and bearish
            crossovers.
          </p>
        </div>
      )}

      {result && (
        <div className="card scanner-results-card" style={{ marginTop: 18 }}>
          <div className="scanner-summary-bar">
            <div className="scanner-metrics">
              <span className="metric-pill">
                Scanned: <strong>{result.scanned_count}</strong> /{" "}
                {result.total_constituents}
              </span>
              <span className="metric-pill">
                Signals: <strong>{counts.total}</strong>
              </span>
              {result.failed_count > 0 && (
                <span className="metric-pill">
                  Skipped: <strong>{result.failed_count}</strong>
                </span>
              )}
              <span className="metric-pill metric-tip">
                Click any row to run a 1-year backtest
              </span>
            </div>

            <div className="filter-group" role="group" aria-label="Filter crossovers">
              {["All", "Bullish", "Bearish"].map((type) => {
                const count =
                  type === "All"
                    ? counts.total
                    : type === "Bullish"
                    ? counts.bullish
                    : counts.bearish;
                return (
                  <button
                    key={type}
                    type="button"
                    className={`filter-btn ${filterType === type ? "active" : ""}`}
                    onClick={() => setFilterType(type)}
                  >
                    {type} ({count})
                  </button>
                );
              })}
            </div>
          </div>

          {filteredSignals.length === 0 ? (
            <div className="scanner-empty-inline">
              No {filterType === "All" ? "" : `${filterType.toLowerCase()} `}crossovers
              found in the last {result.lookback_days} days. Try increasing{" "}
              <strong>Lookback Days</strong> or <strong>Max Stocks</strong>.
            </div>
          ) : (
            <div className="table-scroll">
              <table className="signals-table">
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Ticker</th>
                    <th>Company</th>
                    <th>Crossover Type</th>
                    <th>Crossover Date</th>
                    <th className="num-col">Close</th>
                    <th className="num-col">SMA {displayShortSma}</th>
                    <th className="num-col">SMA {displayLongSma}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredSignals.map((row) => {
                    const isBullish = row.crossover_type === "Bullish";
                    return (
                      <tr
                        key={row.ticker}
                        className="clickable-row"
                        tabIndex={0}
                        onClick={() => setSelectedStock(row)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelectedStock(row);
                          }
                        }}
                      >
                        <td className="mono-cell rank-cell">#{row.rank}</td>
                        <td className="mono-cell ticker-cell">{row.ticker}</td>
                        <td className="company-cell">{row.company}</td>
                        <td>
                          <span
                            className={`signal-badge ${
                              isBullish ? "signal-bullish" : "signal-bearish"
                            }`}
                          >
                            {isBullish ? (
                              <TrendingUp size={13} />
                            ) : (
                              <TrendingDown size={13} />
                            )}
                            <span>{row.crossover_type}</span>
                          </span>
                        </td>
                        <td className="mono-cell">{row.crossover_date}</td>
                        <td className="num-col mono-cell">
                          {row.close.toFixed(2)}
                        </td>
                        <td className="num-col mono-cell">
                          {row.sma_short.toFixed(2)}
                        </td>
                        <td className="num-col mono-cell">
                          {row.sma_long.toFixed(2)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <BacktestDrawer
        stock={selectedStock}
        shortSma={displayShortSma}
        longSma={displayLongSma}
        onClose={() => setSelectedStock(null)}
        onSessionExpired={onSessionExpired}
      />
    </section>
  );
}
