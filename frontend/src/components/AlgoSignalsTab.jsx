import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Play, Radio, RefreshCw, ShieldAlert, X } from "lucide-react";

function formatSignedPct(value) {
  const num = Number(value || 0);
  const sign = num > 0 ? "+" : num < 0 ? "-" : "+";
  return `${sign}${Math.abs(num).toFixed(2)}%`;
}

function formatPrice(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return num.toFixed(2);
}

export default function AlgoSignalsTab({ workflow }) {
  const {
    scannerLoading,
    scannerError,
    scannedCount,
    algoResults,
    ohlcPrices,
    wsPrices,
    tickStatus,
    gttError,
    runningLive,
    pendingConfirmOrders,
    ensureScannerLoaded,
    loadAlgoSignals,
    runLiveWorkflow,
    confirmAndPlaceLiveGtts,
    cancelPendingConfirm,
  } = workflow;

  const [selectedSymbol, setSelectedSymbol] = useState("");

  useEffect(() => {
    ensureScannerLoaded();
  }, [ensureScannerLoaded]);

  useEffect(() => {
    setSelectedSymbol((prev) =>
      algoResults.some((item) => item.symbol === prev) ? prev : ""
    );
  }, [algoResults]);

  const selectedRow = useMemo(
    () => algoResults.find((item) => item.symbol === selectedSymbol) || null,
    [algoResults, selectedSymbol]
  );

  const totalConfirmValue = useMemo(
    () =>
      pendingConfirmOrders.reduce(
        (sum, item) => sum + Number(item.buy_price || 0) * Number(item.quantity || 1),
        0
      ),
    [pendingConfirmOrders]
  );

  return (
    <section aria-label="Algo Signals">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">High-volume breakout and retest setups</h2>
          <p className="panel-subtitle">
            Scans daily candles for 3x volume 20-day breakouts that retested within 1%
            of the breakout midpoint.
          </p>
        </div>

        <div className="algo-header-actions">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => loadAlgoSignals(true)}
            disabled={scannerLoading || runningLive}
          >
            <RefreshCw size={15} />
            <span>{scannerLoading ? "Loading..." : "Refresh Cache"}</span>
          </button>

          <button
            type="button"
            className="btn btn-primary"
            onClick={runLiveWorkflow}
            disabled={scannerLoading || runningLive}
          >
            {runningLive ? (
              <>
                <span className="spinner spinner-sm" aria-hidden="true" />
                <span>Running...</span>
              </>
            ) : (
              <>
                <Play size={15} />
                <span>Run Live</span>
              </>
            )}
          </button>
        </div>
      </div>

      <div className="scanner-summary-bar algo-summary-bar">
        <div className="scanner-metrics">
          <span className="metric-pill">
            Triggered Breakouts: <strong>{algoResults.length}</strong>
          </span>
          <span className="metric-pill">
            Stocks Scanned: <strong>{scannedCount}</strong>
          </span>
        </div>

        <span className="metric-pill tick-status-pill">
          <Radio size={13} />
          <span>{tickStatus}</span>
        </span>
      </div>

      {(scannerError || gttError) && (
        <div className="alert alert-error" role="alert" style={{ marginTop: 16 }}>
          <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{gttError || scannerError}</span>
        </div>
      )}

      {scannerLoading && algoResults.length === 0 ? (
        <div className="card scanner-empty" style={{ marginTop: 16 }}>
          <div className="algo-loading-inline">
            <span className="spinner spinner-sm" aria-hidden="true" />
            <span>Loading scanner cache...</span>
          </div>
        </div>
      ) : algoResults.length === 0 ? (
        <div className="card scanner-empty" style={{ marginTop: 16 }}>
          <p className="panel-subtitle">
            No breakout retest setups match the current parameters.
          </p>
        </div>
      ) : (
        <div className="card scanner-results-card" style={{ marginTop: 16 }}>
          <div className="algo-table-header">
            <h3 className="algo-table-title">Triggered Breakouts</h3>
          </div>

          <div className="table-scroll">
            <table className="signals-table algo-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Symbol</th>
                  <th className="num-col">Current Price</th>
                  <th>Breakout Date</th>
                  <th className="num-col">Age</th>
                  <th className="num-col">Breakout Vol</th>
                  <th className="num-col">Retest Distance</th>
                  <th className="num-col">Peak Gains</th>
                  <th className="num-col">Retracement</th>
                </tr>
              </thead>
              <tbody>
                {algoResults.map((row, index) => {
                  const wsLtp =
                    row.instrumentToken != null
                      ? wsPrices[row.instrumentToken]
                      : undefined;
                  const ohlcLtp = ohlcPrices[row.symbol];
                  const resolvedPrice =
                    wsLtp !== undefined
                      ? wsLtp
                      : ohlcLtp !== undefined
                      ? ohlcLtp
                      : row.currentPrice;
                  const isSelected = selectedSymbol === row.symbol;

                  return (
                    <tr
                      key={row.symbol}
                      className={`clickable-row ${isSelected ? "selected-row" : ""}`}
                      tabIndex={0}
                      aria-selected={isSelected}
                      onClick={() =>
                        setSelectedSymbol((prev) =>
                          prev === row.symbol ? "" : row.symbol
                        )
                      }
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedSymbol((prev) =>
                            prev === row.symbol ? "" : row.symbol
                          );
                        }
                      }}
                    >
                      <td className="mono-cell rank-cell">{index + 1}</td>
                      <td>
                        <div className="algo-symbol-cell">{row.symbol}</div>
                        <div className="algo-company-sub">{row.companyName}</div>
                      </td>
                      <td className="num-col mono-cell">
                        {formatPrice(resolvedPrice)}
                      </td>
                      <td className="mono-cell">{row.breakoutDate}</td>
                      <td className="num-col mono-cell">{row.daysSince}</td>
                      <td className="num-col mono-cell">
                        {row.volMultiple.toFixed(2)}x
                      </td>
                      <td
                        className={`num-col mono-cell ${
                          row.distanceFromMidpoint >= 0 ? "text-green" : "text-red"
                        }`}
                      >
                        {formatSignedPct(row.distanceFromMidpoint)}
                      </td>
                      <td
                        className={`num-col mono-cell ${
                          row.returnFromCloseToSubHigh >= 0 ? "text-green" : "text-red"
                        }`}
                      >
                        {formatSignedPct(row.returnFromCloseToSubHigh)}
                      </td>
                      <td className="num-col mono-cell text-amber">
                        {formatSignedPct(row.retracementHigh)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {selectedRow && (
            <div className="algo-selected-detail">
              <span>
                <strong>{selectedRow.symbol}</strong> ({selectedRow.companyName})
              </span>
              <span className="mono-cell">
                Breakout Low/High: {selectedRow.breakoutLow.toFixed(2)} –{" "}
                {selectedRow.breakoutHigh.toFixed(2)}
              </span>
              <span className="mono-cell">
                Midpoint: {selectedRow.midpoint.toFixed(2)}
              </span>
              <span className="mono-cell">
                Prev 20D High: {selectedRow.prevHigh.toFixed(2)}
              </span>
              <span className="mono-cell">
                Post-Breakout High: {selectedRow.maxPriceAfter.toFixed(2)}
              </span>
            </div>
          )}
        </div>
      )}

      {pendingConfirmOrders.length > 0 && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Live GTT Placement"
        >
          <div className="modal-card">
            <div className="modal-header">
              <div className="modal-title-group">
                <ShieldAlert size={20} className="text-amber" />
                <h3 className="modal-title">Confirm Live Zerodha GTT Orders</h3>
              </div>
              <button
                type="button"
                className="icon-toggle-btn drawer-close-btn"
                onClick={cancelPendingConfirm}
                aria-label="Cancel live GTT placement"
              >
                <X size={18} />
              </button>
            </div>

            <p className="panel-subtitle" style={{ marginBottom: 14 }}>
              You are about to place <strong>real single-leg CNC BUY GTT</strong>{" "}
              orders on your Zerodha account. Stoploss is planned after buy execution
              and is not placed automatically right now.
            </p>

            <div className="table-scroll modal-table-wrap">
              <table className="signals-table trades-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th className="num-col">Qty</th>
                    <th className="num-col">Buy Trigger (₹)</th>
                    <th className="num-col">Planned SL (₹)</th>
                    <th className="num-col">Last Price (₹)</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingConfirmOrders.map((order) => (
                    <tr key={order.symbol}>
                      <td className="algo-symbol-cell">{order.symbol}</td>
                      <td className="num-col mono-cell">{order.quantity}</td>
                      <td className="num-col mono-cell">
                        {Number(order.buy_price).toFixed(2)}
                      </td>
                      <td className="num-col mono-cell">
                        {Number(order.stoploss).toFixed(2)}
                      </td>
                      <td className="num-col mono-cell">
                        {Number(order.last_price).toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="modal-footer">
              <span className="modal-total">
                Est. Total Buy Value:{" "}
                <strong className="mono-cell">
                  ₹{totalConfirmValue.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </strong>
              </span>

              <div className="modal-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={cancelPendingConfirm}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={confirmAndPlaceLiveGtts}
                >
                  Confirm &amp; Place Live GTTs
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
