/**
 * Lightweight API client for the FastAPI backend.
 * Uses relative `/api/...` paths so Vite's dev proxy handles forwarding to FastAPI.
 * Note: Access tokens are never returned by the backend or stored in the browser.
 */

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const error = new Error(data.detail || data.message || "Request failed");
    error.status = response.status;
    throw error;
  }

  return data;
}

export function getSessionStatus() {
  return request("/api/auth/session");
}

export function getKiteLoginUrl(apiKey = "") {
  const query = apiKey.trim()
    ? `?api_key=${encodeURIComponent(apiKey.trim())}`
    : "";
  return request(`/api/auth/login-url${query}`);
}

export function loginWithKite({ apiKey, apiSecret, requestToken }) {
  return request("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({
      api_key: apiKey,
      api_secret: apiSecret,
      request_token: requestToken,
    }),
  });
}

export function logoutSession() {
  return request("/api/auth/logout", {
    method: "POST",
  });
}

export function getUserProfile() {
  return request("/api/profile");
}

export function generateSmaSignals({ shortSma, longSma, lookbackDays, maxStocks }) {
  return request("/api/signals/sma-crossover", {
    method: "POST",
    body: JSON.stringify({
      short_sma: Number(shortSma),
      long_sma: Number(longSma),
      lookback_days: Number(lookbackDays),
      max_stocks: Number(maxStocks),
    }),
  });
}

export function runStockBacktest({ ticker, shortSma, longSma, lookbackDays, capital }) {
  return request("/api/signals/backtest", {
    method: "POST",
    body: JSON.stringify({
      ticker,
      short_sma: Number(shortSma),
      long_sma: Number(longSma),
      lookback_days: Number(lookbackDays),
      capital: Number(capital),
    }),
  });
}

export function getScannerData(refresh = false) {
  const query = refresh ? "?refresh=true" : "";
  return request(`/api/scanner-data${query}`);
}

export function getOhlcSnapshot(symbols = []) {
  if (!symbols.length) {
    return Promise.resolve({ quotes: {} });
  }
  const param = encodeURIComponent(symbols.join(","));
  return request(`/api/ohlc?symbols=${param}`);
}

export function checkGttState(orders = []) {
  return request("/api/algo-orders/gtt-state", {
    method: "POST",
    body: JSON.stringify({ orders }),
  });
}

export function placeLiveGtt(orders = [], confirmLive = false) {
  return request("/api/algo-orders/live-gtt", {
    method: "POST",
    body: JSON.stringify({ confirm_live: confirmLive, orders }),
  });
}
