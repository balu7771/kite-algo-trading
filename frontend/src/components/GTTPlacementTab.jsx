import { useEffect } from "react";
import { AlertCircle, Radio } from "lucide-react";

function formatPriceOrWaiting(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return "Waiting";
  }
  return Number(value).toFixed(2);
}

function formatOptionalPrice(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return "N/A";
  }
  return Number(value).toFixed(2);
}

function getStatusClass(status) {
  switch (status) {
    case "success":
    case "ready":
    case "clear":
      return "gtt-badge gtt-badge-green";
    case "already_active":
    case "planned_after_buy":
    case "waiting_for_ltp":
    case "waiting":
    case "checking":
      return "gtt-badge gtt-badge-blue";
    case "blocked":
    case "failed":
    case "invalid":
    case "not_available":
    case "position_exists":
    case "day_buy_order_exists":
      return "gtt-badge gtt-badge-red";
    default:
      return "gtt-badge";
  }
}

export default function GTTPlacementTab({ workflow }) {
  const {
    scannerLoading,
    scannerError,
    gttError,
    gttRows,
    tickStatus,
    ensureScannerLoaded,
  } = workflow;

  useEffect(() => {
    ensureScannerLoaded();
  }, [ensureScannerLoaded]);

  return (
    <section aria-label="GTT Placement">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">GTT Order Placement</h2>
          <p className="panel-subtitle">
            Read-only status from Algo Signals · Qty 1 · Buy GTT at breakout candle low ·
            Stoploss 5% below buy · State from Kite orders, positions, holdings, and GTTs
          </p>
        </div>

        <span className="metric-pill tick-status-pill">
          <Radio size={13} />
          <span>{tickStatus}</span>
        </span>
      </div>

      {(scannerError || gttError) && (
        <div className="alert alert-error" role="alert" style={{ marginBottom: 16 }}>
          <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{gttError || scannerError}</span>
        </div>
      )}

      {scannerLoading && gttRows.length === 0 ? (
        <div className="card scanner-empty">
          <div className="algo-loading-inline">
            <span className="spinner spinner-sm" aria-hidden="true" />
            <span>Loading scanner cache...</span>
          </div>
        </div>
      ) : gttRows.length === 0 ? (
        <div className="card scanner-empty">
          <p className="panel-subtitle">
            No breakout retest setups match the current parameters.
          </p>
        </div>
      ) : (
        <div className="card scanner-results-card">
          <div className="algo-table-header">
            <h3 className="algo-table-title">Kite GTT Placement</h3>
          </div>

          <div className="table-scroll">
            <table className="signals-table algo-table gtt-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Symbol</th>
                  <th className="num-col">Qty</th>
                  <th className="num-col">Buy</th>
                  <th className="num-col">Stoploss</th>
                  <th className="num-col">Last Price</th>
                  <th>Account State</th>
                  <th>Buy Status</th>
                  <th>Buy Trigger</th>
                  <th>Day Buy Order</th>
                  <th className="num-col">Position Qty</th>
                  <th>Stoploss Status</th>
                  <th>Stoploss Trigger</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {gttRows.map((row) => (
                  <tr key={row.symbol}>
                    <td className="mono-cell rank-cell">{row.rank}</td>
                    <td className="algo-symbol-cell">{row.symbol}</td>
                    <td className="num-col mono-cell">{row.quantity}</td>
                    <td className="num-col mono-cell">
                      {formatOptionalPrice(row.buy_price)}
                    </td>
                    <td className="num-col mono-cell">
                      {formatOptionalPrice(row.stoploss)}
                    </td>
                    <td className="num-col mono-cell">
                      {formatPriceOrWaiting(row.last_price)}
                    </td>
                    <td>
                      <span className={getStatusClass(row.account_state)}>
                        {row.account_state}
                      </span>
                    </td>
                    <td>
                      <span className={getStatusClass(row.buy_status)}>
                        {row.buy_status}
                      </span>
                    </td>
                    <td className="mono-cell">{row.buy_trigger_id || "—"}</td>
                    <td className="mono-cell">
                      {row.day_buy_order_id
                        ? `${row.day_buy_order_id} (${row.day_buy_order_status || "OPEN"})`
                        : "—"}
                    </td>
                    <td className="num-col mono-cell">{row.position_quantity}</td>
                    <td>
                      <span className={getStatusClass(row.stoploss_status)}>
                        {row.stoploss_status}
                      </span>
                    </td>
                    <td className="mono-cell">{row.stoploss_trigger_id || "—"}</td>
                    <td className="gtt-message-cell">{row.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
