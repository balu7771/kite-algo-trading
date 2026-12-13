import assert from "node:assert/strict";
import test from "node:test";
import { scanBreakoutRetestSetups } from "./breakoutRetestScanner.js";

function buildBaseCandles(count, startDate = "2026-10-01") {
  const start = new Date(`${startDate}T00:00:00Z`);
  const list = [];
  for (let i = 0; i < count; i += 1) {
    const dt = new Date(start.getTime() + i * 86400000);
    list.push({
      date: dt.toISOString().slice(0, 10),
      open: 100,
      high: 102,
      low: 98,
      close: 100,
      volume: 1000,
    });
  }
  return list;
}

test("detects breakout retest setups, computes metrics, and sorts by age then distance", () => {
  // Stock A: age = 2, distanceFromMidpoint = 0% (midpoint = (114+106)/2 = 110)
  const candlesA = buildBaseCandles(25);
  // Breakout at index 22 (age = 2, latestIndex = 24)
  candlesA[22] = {
    date: "2026-10-23T00:00:00+05:30",
    open: "105",
    high: "114",
    low: "106",
    close: "112",
    volume: "3500",
  };
  candlesA[23] = {
    date: "2026-10-24",
    open: 112,
    high: 120,
    low: 111,
    close: 116,
    volume: 1500,
  };
  candlesA[24] = {
    date: "2026-10-25",
    open: 115,
    high: 115,
    low: 109,
    close: 110,
    volume: 1200,
  };

  // Stock B: age = 2, distanceFromMidpoint = +0.5% (sorts after Stock A on tie)
  const candlesB = buildBaseCandles(25);
  candlesB[22] = {
    date: "2026-10-23",
    open: 105,
    high: 114,
    low: 106,
    close: 112,
    volume: 3000,
  };
  candlesB[23] = {
    date: "2026-10-24",
    open: 112,
    high: 118,
    low: 111,
    close: 115,
    volume: 1200,
  };
  candlesB[24] = {
    date: "2026-10-25",
    open: 115,
    high: 115,
    low: 110,
    close: 110.55,
    volume: 1100,
  };

  // Stock C: age = 1 (younger than A and B -> should rank #1)
  const candlesC = buildBaseCandles(25);
  candlesC[23] = {
    date: "2026-10-24",
    open: 105,
    high: 114,
    low: 106,
    close: 112,
    volume: 4000,
  };
  candlesC[24] = {
    date: "2026-10-25",
    open: 112,
    high: 116,
    low: 109,
    close: 110.2,
    volume: 1200,
  };

  // Stock D: fails because subsequent high did not exceed breakoutHigh
  const candlesD = buildBaseCandles(25);
  candlesD[22] = {
    date: "2026-10-23",
    open: 105,
    high: 114,
    low: 106,
    close: 112,
    volume: 3500,
  };
  candlesD[23] = { date: "2026-10-24", open: 112, high: 114, low: 109, close: 110, volume: 1000 };
  candlesD[24] = { date: "2026-10-25", open: 110, high: 112, low: 109, close: 110, volume: 1000 };

  const { scannedCount, results } = scanBreakoutRetestSetups([
    { symbol: "STOCKB", company_name: "Stock B Ltd", instrument_token: 2, candles: candlesB },
    { symbol: "STOCKA", company_name: "Stock A Ltd", instrument_token: 1, candles: candlesA },
    { symbol: "STOCKC", company_name: "Stock C Ltd", instrument_token: 3, candles: candlesC },
    { symbol: "STOCKD", company_name: "Stock D Ltd", instrument_token: 4, candles: candlesD },
    { symbol: "SHORT", company_name: "Too Few Candles", instrument_token: 5, candles: buildBaseCandles(24) },
  ]);

  assert.equal(scannedCount, 5);
  assert.deepEqual(
    results.map((r) => r.symbol),
    ["STOCKC", "STOCKA", "STOCKB"]
  );

  const a = results[1];
  assert.equal(a.breakoutDate, "2026-10-23");
  assert.equal(a.bIndex, 22);
  assert.equal(a.daysSince, 2);
  assert.equal(a.breakoutLow, 106);
  assert.equal(a.breakoutHigh, 114);
  assert.equal(a.midpoint, 110);
  assert.equal(a.distanceFromMidpoint, 0);
  assert.equal(a.volMultiple, 3.5);
  assert.equal(a.prevHigh, 102);
  assert.equal(a.maxPriceAfter, 120);
  assert.ok(Math.abs(a.returnFromCloseToSubHigh - ((120 - 112) / 112) * 100) < 1e-9);
  assert.ok(Math.abs(a.retracementHigh - ((120 - 110) / 120) * 100) < 1e-9);
  assert.equal(a.candles.length, 25);
});
