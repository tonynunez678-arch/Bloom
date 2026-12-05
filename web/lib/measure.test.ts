import assert from "node:assert/strict";
import { test } from "node:test";
import {
  dbfsToSpl, distanceM, leqDbfs, mbps, noiseBand, rampedSpeed,
} from "./measure.ts";

test("distanceM matches a known downtown San Jose distance", () => {
  // Philz Coffee to Nirvana Soul: ~329 m (checked against PostGIS).
  const d = distanceM([37.333597, -121.885099], [37.331119, -121.887134]);
  assert.ok(Math.abs(d - 329) < 3, `got ${d}`);
});

test("mbps", () => {
  assert.equal(mbps(1_000_000, 1), 8);
  assert.equal(mbps(1_000_000, 0), 0);
});

test("rampedSpeed stops once a sample is long enough", async () => {
  const tried: number[] = [];
  // 8 Mbps link: 1 MB takes 1 s, 4 MB takes 4 s.
  const result = await rampedSpeed([250_000, 1_000_000, 4_000_000, 16_000_000], async (b) => {
    tried.push(b);
    return (b * 8) / 8e6;
  });
  assert.deepEqual(tried, [250_000, 1_000_000, 4_000_000]);
  assert.equal(result, 8);
});

test("leqDbfs: full-scale square wave is 0 dBFS, silence is -Infinity", () => {
  assert.equal(leqDbfs([new Float32Array([1, -1, 1, -1])]), 0);
  assert.equal(leqDbfs([new Float32Array(4)]), -Infinity);
  // Amplitude 0.1 -> -20 dBFS
  assert.ok(Math.abs(leqDbfs([new Float32Array([0.1, -0.1])]) + 20) < 1e-6);
});

test("dbfsToSpl clamps to the API's 0-140 range", () => {
  assert.equal(dbfsToSpl(-60, 110), 50);
  assert.equal(dbfsToSpl(-Infinity), 0);
  assert.equal(dbfsToSpl(50, 110), 140);
});

test("noiseBand matches the API thresholds", () => {
  assert.equal(noiseBand(54.9), "quiet");
  assert.equal(noiseBand(55), "moderate");
  assert.equal(noiseBand(70), "loud");
});
