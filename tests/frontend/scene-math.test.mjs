// Unit tests for the illustrative animation's pure geometry and timing. Run: node --test tests/frontend
import assert from "node:assert/strict";
import { test } from "node:test";

import { beamVector, CYCLE_SECONDS, easeInOut, interleave, nucleonLayout, nucleusRadius, productMotion, timeline } from "../../frontend/scripts/scene-math.js";

test("nucleon layout has the right counts and stays inside the nucleus", () => {
  for (const [Z, N] of [[1, 0], [1, 1], [1, 2], [2, 2], [5, 6], [26, 30], [92, 146]]) {
    const L = nucleonLayout(Z, N);
    assert.equal(L.positions.length, Z + N);
    assert.equal(L.isProton.filter(Boolean).length, Z);
    for (const [x, y, z] of L.positions) assert.ok(Math.hypot(x, y, z) <= 1 + 1e-9);
    assert.ok(L.nucleonRadius > 0 && L.nucleonRadius < 1);
  }
});

test("nucleon layout is deterministic, caps large nuclei and rejects invalid input", () => {
  assert.deepEqual(nucleonLayout(6, 6), nucleonLayout(6, 6));
  const big = nucleonLayout(118, 176, { maxDrawn: 120 });
  assert.equal(big.drawn, 120);
  assert.ok(big.truncated);
  assert.equal(big.isProton.filter(Boolean).length, Math.round((118 / 294) * 120));
  assert.throws(() => nucleonLayout(0, 0), RangeError);
  assert.throws(() => nucleonLayout(-1, 2), RangeError);
});

test("protons are spread evenly through the layout", () => {
  const flags = interleave(10, 4);
  assert.equal(flags.filter(Boolean).length, 4);
  assert.ok(!flags.slice(0, 3).every(Boolean));
});

test("nucleus radius scales as A^(1/3) and with the size control", () => {
  assert.ok(Math.abs(nucleusRadius(8) / nucleusRadius(1) - 2) < 1e-12);
  assert.ok(Math.abs(nucleusRadius(4, 2) / nucleusRadius(4, 1) - 2) < 1e-12);
});

test("two-body products move back to back with momentum-balanced speeds", () => {
  const [n, alpha] = productMotion([{ A: 1 }, { A: 4 }]);
  assert.equal(n.speed, 1);
  assert.ok(Math.abs(alpha.speed - 0.25) < 1e-12);
  // 1·v_n·dir_n + 4·v_α·dir_α = 0
  for (let k = 0; k < 3; k += 1) assert.ok(Math.abs(1 * n.speed * n.dir[k] + 4 * alpha.speed * alpha.dir[k]) < 1e-12);
});

test("photons are fastest and the partner recoils slightly", () => {
  const [gamma, he3] = productMotion([{ A: 0 }, { A: 3 }]);
  assert.equal(gamma.speed, 1);
  assert.ok(he3.speed < 0.1);
});

test("three alphas fly apart symmetrically", () => {
  const m = productMotion([{ A: 4 }, { A: 4 }, { A: 4 }]);
  const sum = [0, 1].map((k) => m.reduce((s, p) => s + p.speed * p.dir[k], 0));
  assert.ok(Math.hypot(...sum) < 1e-12);
});

test("timeline walks through the phases and repeats", () => {
  assert.equal(timeline(0).phase, "approach");
  assert.equal(timeline(2.3).phase, "flash");
  assert.equal(timeline(3.0).phase, "products");
  assert.equal(timeline(CYCLE_SECONDS - 0.01).phase, "rest");
  const next = timeline(CYCLE_SECONDS + 0.1);
  assert.equal(next.phase, "approach");
  assert.equal(next.cycle, 1);
  assert.ok(next.progress > 0 && next.progress < 1);
});

test("beam directions and easing", () => {
  assert.deepEqual(beamVector("up"), [0, 1, 0]);
  assert.deepEqual(beamVector("nonsense"), [1, 0, 0]);
  assert.equal(easeInOut(0), 0);
  assert.equal(easeInOut(1), 1);
  assert.equal(easeInOut(0.5), 0.5);
});
