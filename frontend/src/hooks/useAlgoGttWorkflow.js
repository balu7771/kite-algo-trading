import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  checkGttState,
  getOhlcSnapshot,
  getScannerData,
  placeLiveGtt,
} from "../api/client";
import { scanBreakoutRetestSetups } from "../utils/breakoutRetestScanner";

const BLOCKED_STATES = new Set([
  "blocked",
  "already_active",
  "position_exists",
  "day_buy_order_exists",
]);

function buildGttCandidates(signals, wsPrices, ohlcPrices) {
  return signals.map((row) => {
    const buyPrice = Number.isFinite(Number(row.breakoutLow))
      ? Number(row.breakoutLow)
      : null;
    const stoploss =
      buyPrice !== null ? Number((buyPrice * 0.95).toFixed(4)) : null;

    const wsLtp =
      row.instrumentToken != null ? wsPrices[row.instrumentToken] : undefined;
    const ohlcLtp = ohlcPrices[row.symbol];
    const lastPrice =
      wsLtp !== undefined
        ? Number(wsLtp)
        : ohlcLtp !== undefined
        ? Number(ohlcLtp)
        : null;

    return {
      symbol: row.symbol,
      quantity: 1,
      buy_price: buyPrice,
      stoploss,
      last_price: lastPrice,
    };
  });
}

function indexBySymbol(orders = []) {
  const map = {};
  for (const row of orders) {
    if (row?.symbol) {
      map[row.symbol] = row;
    }
  }
  return map;
}

export function useAlgoGttWorkflow(onSessionExpired) {
  const [scannerLoading, setScannerLoading] = useState(false);
  const [hasLoadedScanner, setHasLoadedScanner] = useState(false);
  const [scannerError, setScannerError] = useState("");
  const [scannedCount, setScannedCount] = useState(0);
  const [algoResults, setAlgoResults] = useState([]);

  const [ohlcPrices, setOhlcPrices] = useState({});
  const [wsPrices, setWsPrices] = useState({});
  const [tickStatus, setTickStatus] = useState("Idle");

  const [gttStateBySymbol, setGttStateBySymbol] = useState({});
  const [gttError, setGttError] = useState("");
  const [runningLive, setRunningLive] = useState(false);
  const [pendingConfirmOrders, setPendingConfirmOrders] = useState([]);

  const wsRef = useRef(null);
  const wsPricesRef = useRef({});
  wsPricesRef.current = wsPrices;

  const closeSocket = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
  }, []);

  const fetchMergedOhlc = useCallback(async (signals) => {
    if (!signals.length) {
      setOhlcPrices({});
      return {};
    }
    try {
      const snapshot = await getOhlcSnapshot(signals.map((s) => s.symbol));
      const nextMap = {};
      Object.entries(snapshot.quotes || {}).forEach(([sym, quote]) => {
        if (quote && Number.isFinite(Number(quote.last_price))) {
          nextMap[sym] = Number(quote.last_price);
        }
      });
      setOhlcPrices(nextMap);
      return nextMap;
    } catch {
      return {};
    }
  }, []);

  const refreshGttStateReadOnly = useCallback(
    async (signals, nextOhlc = {}) => {
      if (!signals.length) {
        setGttStateBySymbol({});
        return [];
      }
      const candidates = buildGttCandidates(signals, wsPricesRef.current, nextOhlc);
      try {
        const res = await checkGttState(candidates);
        const rows = res.orders || [];
        setGttStateBySymbol(indexBySymbol(rows));
        return rows;
      } catch (err) {
        if (err.status === 401) {
          onSessionExpired("Your Kite session expired. Please log in again.");
          return [];
        }
        setGttError(err.message || "Unable to fetch Kite GTT state.");
        return [];
      }
    },
    [onSessionExpired]
  );

  const loadAlgoSignals = useCallback(
    async (forceRefresh = false) => {
      setScannerLoading(true);
      setScannerError("");
      setGttError("");

      try {
        const payload = await getScannerData(forceRefresh);
        const { scannedCount: count, results: nextResults } = scanBreakoutRetestSetups(
          payload.stocks || []
        );
        setScannedCount(count);
        setAlgoResults(nextResults);
        setHasLoadedScanner(true);

        const nextOhlc = await fetchMergedOhlc(nextResults);
        await refreshGttStateReadOnly(nextResults, nextOhlc);
      } catch (err) {
        if (err.status === 401) {
          onSessionExpired("Your Kite session expired. Please log in again.");
          return;
        }
        setScannerError(err.message || "Failed to load scanner cache.");
        setAlgoResults([]);
        setScannedCount(0);
        setGttStateBySymbol({});
      } finally {
        setScannerLoading(false);
      }
    },
    [fetchMergedOhlc, refreshGttStateReadOnly, onSessionExpired]
  );

  const ensureScannerLoaded = useCallback(() => {
    if (!hasLoadedScanner && !scannerLoading) {
      loadAlgoSignals(false);
    }
  }, [hasLoadedScanner, scannerLoading, loadAlgoSignals]);

  // Manage one shared WebSocket subscription for current Algo Signals tokens
  const tokenKey = useMemo(
    () =>
      algoResults
        .map((r) => r.instrumentToken)
        .filter((t) => t !== null && t !== undefined)
        .join(","),
    [algoResults]
  );

  useEffect(() => {
    if (!tokenKey) {
      closeSocket();
      setTickStatus(scannerLoading ? "Waiting for scanner..." : "No active subscriptions");
      return undefined;
    }

    let cancelled = false;
    const tokens = tokenKey.split(",");
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProtocol}//${window.location.host}/ws/ticks?tokens=${encodeURIComponent(
      tokenKey
    )}&mode=full`;

    setTickStatus(`Connecting (${tokens.length} tokens)...`);
    const socket = new WebSocket(wsUrl);
    wsRef.current = socket;

    socket.onopen = () => {
      if (!cancelled) {
        setTickStatus(`Subscribed (${tokens.length} tokens, full)`);
      }
    };

    socket.onmessage = (event) => {
      if (cancelled) return;
      try {
        const payload = JSON.parse(event.data);
        if (payload.type === "status") {
          if (payload.status === "connected") {
            setTickStatus(
              `Live ticks active (${payload.subscribed ?? tokens.length} tokens, full)`
            );
          } else if (payload.status === "error") {
            setTickStatus(payload.message || "Live tick stream unavailable");
          }
          return;
        }

        const tickList = Array.isArray(payload)
          ? payload
          : Array.isArray(payload.ticks)
          ? payload.ticks
          : [];

        if (tickList.length > 0) {
          setWsPrices((prev) => {
            const updated = { ...prev };
            for (const tick of tickList) {
              const token = tick.instrument_token;
              const ltp = Number(tick.last_price);
              if (token !== undefined && Number.isFinite(ltp)) {
                updated[token] = ltp;
              }
            }
            return updated;
          });
        }
      } catch {
        // Ignore non-JSON frames
      }
    };

    socket.onerror = () => {
      if (!cancelled) {
        setTickStatus("Live ticks error (using OHLC / close fallback)");
      }
    };

    socket.onclose = () => {
      if (!cancelled) {
        setTickStatus((prev) =>
          prev.startsWith("Live ticks error") || prev.includes("unavailable")
            ? prev
            : "Tick stream closed (using OHLC / close fallback)"
        );
      }
    };

    return () => {
      cancelled = true;
      socket.close();
      if (wsRef.current === socket) {
        wsRef.current = null;
      }
    };
  }, [tokenKey, scannerLoading, closeSocket]);

  useEffect(() => () => closeSocket(), [closeSocket]);

  const runLiveWorkflow = useCallback(async () => {
    setRunningLive(true);
    setGttError("");
    setScannerError("");
    setPendingConfirmOrders([]);

    try {
      const payload = await getScannerData(true);
      const { scannedCount: count, results: freshSignals } = scanBreakoutRetestSetups(
        payload.stocks || []
      );
      setScannedCount(count);
      setAlgoResults(freshSignals);
      setHasLoadedScanner(true);

      const nextOhlc = await fetchMergedOhlc(freshSignals);
      if (freshSignals.length === 0) {
        setGttStateBySymbol({});
        setRunningLive(false);
        return;
      }

      const candidates = buildGttCandidates(freshSignals, wsPricesRef.current, nextOhlc);
      const stateResp = await checkGttState(candidates);
      const stateRows = stateResp.orders || [];
      setGttStateBySymbol(indexBySymbol(stateRows));

      const readyOrders = stateRows
        .filter(
          (row) =>
            row.buy_price !== null &&
            row.stoploss !== null &&
            row.last_price !== null &&
            row.buy_status === "ready" &&
            !BLOCKED_STATES.has(row.account_state) &&
            !BLOCKED_STATES.has(row.buy_status)
        )
        .map((row) => ({
          symbol: row.symbol,
          quantity: row.quantity,
          buy_price: row.buy_price,
          stoploss: row.stoploss,
          last_price: row.last_price,
        }));

      if (readyOrders.length > 0) {
        setPendingConfirmOrders(readyOrders);
      } else {
        setRunningLive(false);
      }
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired("Your Kite session expired. Please log in again.");
        return;
      }
      setGttError(err.message || "Run Live failed.");
      setRunningLive(false);
    }
  }, [fetchMergedOhlc, onSessionExpired]);

  const confirmAndPlaceLiveGtts = useCallback(async () => {
    if (!pendingConfirmOrders.length) {
      setRunningLive(false);
      return;
    }

    const ordersToPlace = pendingConfirmOrders;
    setPendingConfirmOrders([]);

    try {
      const liveResp = await placeLiveGtt(ordersToPlace, true);
      const placedMap = indexBySymbol(liveResp.orders || []);
      setGttStateBySymbol((prev) => ({
        ...prev,
        ...placedMap,
      }));
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired("Your Kite session expired. Please log in again.");
        return;
      }
      setGttError(err.message || "Unable to place GTT orders.");
    } finally {
      setRunningLive(false);
    }
  }, [pendingConfirmOrders, onSessionExpired]);

  const cancelPendingConfirm = useCallback(() => {
    setPendingConfirmOrders([]);
    setRunningLive(false);
  }, []);

  // Derive GTT Placement rows strictly from current Algo Signals
  const gttRows = useMemo(
    () =>
      algoResults.map((signal, index) => {
        const backendRow = gttStateBySymbol[signal.symbol];
        const wsLtp =
          signal.instrumentToken != null
            ? wsPrices[signal.instrumentToken]
            : undefined;
        const ohlcLtp = ohlcPrices[signal.symbol];
        const liveLastPrice =
          wsLtp !== undefined
            ? Number(wsLtp)
            : ohlcLtp !== undefined
            ? Number(ohlcLtp)
            : null;

        const fallbackBuy = Number.isFinite(Number(signal.breakoutLow))
          ? Number(signal.breakoutLow)
          : null;
        const fallbackSl =
          fallbackBuy !== null ? Number((fallbackBuy * 0.95).toFixed(2)) : null;

        return {
          rank: index + 1,
          symbol: signal.symbol,
          quantity: backendRow?.quantity ?? 1,
          buy_price: backendRow ? backendRow.buy_price : fallbackBuy,
          stoploss: backendRow ? backendRow.stoploss : fallbackSl,
          last_price: liveLastPrice ?? backendRow?.last_price ?? null,
          account_state: backendRow?.account_state ?? "checking",
          buy_status: backendRow?.buy_status ?? "checking",
          buy_trigger_id: backendRow?.buy_trigger_id ?? null,
          day_buy_order_id: backendRow?.day_buy_order_id ?? null,
          day_buy_order_status: backendRow?.day_buy_order_status ?? null,
          position_quantity: backendRow?.position_quantity ?? 0,
          stoploss_status: backendRow?.stoploss_status ?? "planned_after_buy",
          stoploss_trigger_id: backendRow?.stoploss_trigger_id ?? null,
          message: backendRow?.message ?? "Checking Kite state...",
        };
      }),
    [algoResults, gttStateBySymbol, wsPrices, ohlcPrices]
  );

  return {
    scannerLoading,
    scannerError,
    scannedCount,
    algoResults,
    ohlcPrices,
    wsPrices,
    tickStatus,
    gttRows,
    gttError,
    runningLive,
    pendingConfirmOrders,
    ensureScannerLoaded,
    loadAlgoSignals,
    runLiveWorkflow,
    confirmAndPlaceLiveGtts,
    cancelPendingConfirm,
  };
}
