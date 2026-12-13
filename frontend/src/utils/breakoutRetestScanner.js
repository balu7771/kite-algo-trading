/**
 * High-volume breakout and retest scanner on normalized daily candles.
 */

export const SCANNER_PARAMS = {
  volumeLookback: 20,
  volumeMultiplier: 3,
  priceLookback: 20,
  maxBreakoutAge: 20,
  midpointTolerancePct: 1,
  minCandles: 25,
};

function formatCandleDate(rawDate) {
  if (!rawDate) return "";
  const str = String(rawDate).trim();
  if (/^\d{4}-\d{2}-\d{2}/.test(str)) {
    return str.slice(0, 10);
  }
  const parsed = new Date(str);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toISOString().slice(0, 10);
}

export function normalizeCandles(rawCandles = []) {
  return rawCandles
    .map((candle) => ({
      date: formatCandleDate(candle.date),
      open: Number(candle.open),
      high: Number(candle.high),
      low: Number(candle.low),
      close: Number(candle.close),
      volume: Number(candle.volume),
    }))
    .filter(
      (c) =>
        c.date &&
        Number.isFinite(c.open) &&
        Number.isFinite(c.high) &&
        Number.isFinite(c.low) &&
        Number.isFinite(c.close) &&
        Number.isFinite(c.volume)
    )
    .sort((a, b) => a.date.localeCompare(b.date));
}

export function scanBreakoutRetestSetups(stocks = []) {
  const {
    volumeLookback,
    volumeMultiplier,
    priceLookback,
    maxBreakoutAge,
    midpointTolerancePct,
    minCandles,
  } = SCANNER_PARAMS;

  const lookback = Math.max(volumeLookback, priceLookback);
  let scannedCount = 0;
  const results = [];

  for (const stock of stocks) {
    scannedCount += 1;
    const candles = normalizeCandles(stock.candles || []);

    if (candles.length < minCandles) {
      continue;
    }

    const latestIndex = candles.length - 1;
    const latestCandle = candles[latestIndex];
    const minCandidateIndex = Math.max(lookback, latestIndex - maxBreakoutAge);

    for (let i = latestIndex - 1; i >= minCandidateIndex; i -= 1) {
      const breakoutCandle = candles[i];
      const prevVolumeWindow = candles.slice(i - volumeLookback, i);
      const prevPriceWindow = candles.slice(i - priceLookback, i);

      if (prevVolumeWindow.length < volumeLookback || prevPriceWindow.length < priceLookback) {
        continue;
      }

      const avgVol =
        prevVolumeWindow.reduce((sum, c) => sum + c.volume, 0) / volumeLookback;
      if (!Number.isFinite(avgVol) || avgVol <= 0) {
        continue;
      }

      const prevHigh = Math.max(...prevPriceWindow.map((c) => c.high));

      const isGreen = breakoutCandle.close > breakoutCandle.open;
      const hasVolumeSpike = breakoutCandle.volume >= volumeMultiplier * avgVol;
      const brokePrevHigh = breakoutCandle.close > prevHigh;

      if (!isGreen || !hasVolumeSpike || !brokePrevHigh) {
        continue;
      }

      const subsequentCandles = candles.slice(i + 1);
      if (subsequentCandles.length === 0) {
        continue;
      }

      const maxPriceAfter = Math.max(...subsequentCandles.map((c) => c.high));
      if (!(maxPriceAfter > breakoutCandle.high)) {
        continue;
      }

      const midpoint = (breakoutCandle.high + breakoutCandle.low) / 2;
      if (!Number.isFinite(midpoint) || midpoint <= 0) {
        continue;
      }

      const currentPrice = latestCandle.close;
      const distanceFromMidpoint = ((currentPrice - midpoint) / midpoint) * 100;
      const daysSince = latestIndex - i;

      if (Math.abs(distanceFromMidpoint) > midpointTolerancePct || daysSince > maxBreakoutAge) {
        continue;
      }

      const volMultiple = breakoutCandle.volume / avgVol;
      const returnFromCloseToSubHigh =
        breakoutCandle.close > 0
          ? ((maxPriceAfter - breakoutCandle.close) / breakoutCandle.close) * 100
          : 0;
      const retracementHigh =
        maxPriceAfter > 0
          ? ((maxPriceAfter - currentPrice) / maxPriceAfter) * 100
          : 0;

      results.push({
        symbol: stock.symbol,
        companyName:
          stock.company_name || stock.companyName || stock.company || stock.symbol,
        instrumentToken: stock.instrument_token ?? stock.instrumentToken ?? null,
        currentPrice,
        breakoutDate: breakoutCandle.date,
        bIndex: i,
        daysSince,
        breakoutLow: breakoutCandle.low,
        breakoutHigh: breakoutCandle.high,
        midpoint,
        distanceFromMidpoint,
        volMultiple,
        prevHigh,
        maxPriceAfter,
        returnFromCloseToSubHigh,
        retracementHigh,
        candles,
      });

      break;
    }
  }

  results.sort((a, b) => {
    if (a.daysSince !== b.daysSince) {
      return a.daysSince - b.daysSince;
    }
    return Math.abs(a.distanceFromMidpoint) - Math.abs(b.distanceFromMidpoint);
  });

  return {
    scannedCount,
    results,
  };
}
