// Unit tests for the DOM-free frontend modules. Run: node --test tests/frontend
import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, createApi } from "../../frontend/scripts/api.js";
import { DASH, fmt, fmtEnergyKeV, fmtEnergyMeV, fmtFactor, fmtSFactor, fmtSci, fmtSigma, fmtWithUnc, NBSP } from "../../frontend/scripts/format.js";
import { createRequestTracker, debounce, getPath, interpolateLogLog, setPath } from "../../frontend/scripts/state.js";

test("request tracker: only the newest request per channel is current", () => {
  const t = createRequestTracker();
  const a = t.begin("graph");
  const b = t.begin("graph");
  const c = t.begin("predict");
  assert.equal(t.isCurrent("graph", a), false);
  assert.equal(t.isCurrent("graph", b), true);
  assert.equal(t.isCurrent("predict", c), true);
});

test("debounce runs once with the last arguments; flush and cancel work", async () => {
  const calls = [];
  const d = debounce((x) => calls.push(x), 20);
  d(1); d(2); d(3);
  await new Promise((r) => setTimeout(r, 40));
  assert.deepEqual(calls, [3]);
  d(4); d.flush();
  assert.deepEqual(calls, [3, 4]);
  d(5); d.cancel();
  await new Promise((r) => setTimeout(r, 40));
  assert.deepEqual(calls, [3, 4]);
});

test("setPath copies and sets nested values; getPath reads them", () => {
  const base = { beam: { width: 2 }, brightness: 1 };
  const next = setPath(base, "beam.width", 5);
  assert.equal(base.beam.width, 2);
  assert.equal(next.beam.width, 5);
  assert.equal(getPath(next, "beam.width"), 5);
  assert.equal(getPath(next, "target.color"), undefined);
});

test("log-log interpolation is exact for power laws and refuses extrapolation", () => {
  const xs = [1, 10, 100];
  const ys = xs.map((x) => 3 * x ** -0.5);
  assert.ok(Math.abs(interpolateLogLog(xs, ys, 30) - 3 * 30 ** -0.5) < 1e-12);
  assert.equal(interpolateLogLog(xs, ys, 0.5), null);
  assert.equal(interpolateLogLog(xs, ys, 1000), null);
});

test("number and unit formatting", () => {
  assert.equal(fmt(17.5893001, 6), "17.5893");
  assert.equal(fmt(null), DASH);
  assert.equal(fmtSci(4.7e-7, 2), `4.7${NBSP}×${NBSP}10⁻⁷`);
  assert.equal(fmtEnergyMeV(17.589), `17.59${NBSP}MeV`);
  assert.equal(fmtEnergyMeV(0.0648), `64.8${NBSP}keV`);
  assert.equal(fmtEnergyKeV(0.5), `500${NBSP}eV`);
  assert.equal(fmtFactor(0.0371), "×1.09");
  assert.equal(fmtSFactor(23297.7), `23.3${NBSP}MeV·b`);
  assert.equal(fmtSFactor(55.2), `55.2${NBSP}keV·b`);
  assert.equal(fmtSigma(5.02), `5.02${NBSP}b`);
  assert.equal(fmtSigma(0.0123), `12.3${NBSP}mb`);
  assert.equal(fmtSigma(4.2e-5), `42${NBSP}µb`);
  assert.equal(fmtWithUnc(17.5893, 4.7e-7, "MeV", 6), `17.5893${NBSP}MeV ± 4.7${NBSP}×${NBSP}10⁻⁷${NBSP}MeV`);
});

function fakeFetch(handler) {
  return async (url, init) => handler(url, init);
}
const json = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body });

test("api client: success, backend errors, network failures and timeouts", async () => {
  const calls = [];
  const ok = createApi({ fetchImpl: fakeFetch((url, init) => { calls.push([url, init.method, init.body]); return json(200, { status: "ok" }); }) });
  assert.deepEqual(await ok.health(), { status: "ok" });
  await ok.predict({ reaction_id: "dt", energy_keV: 50 });
  assert.deepEqual(calls[1], ["/api/ml/predict", "POST", JSON.stringify({ reaction_id: "dt", energy_keV: 50 })]);
  await ok.nuclides(2, true);
  assert.equal(calls[2][0], "/api/nuclides?Z=2&measured_only=true");

  const failing = createApi({ fetchImpl: fakeFetch(() => json(503, { error: { type: "ModelUnavailableError", message: "No trained model" } })) });
  await assert.rejects(failing.modelInfo(), (e) => e instanceof ApiError && e.status === 503 && e.type === "ModelUnavailableError");

  const offline = createApi({ fetchImpl: fakeFetch(() => { throw new TypeError("failed to fetch"); }) });
  await assert.rejects(offline.health(), (e) => e.type === "NetworkError" && e.status === 0);

  const slow = createApi({ timeoutMs: 10, fetchImpl: (url, init) => new Promise((_, reject) => init.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })))) });
  await assert.rejects(slow.health(), (e) => e.type === "Timeout");

  const html = createApi({ fetchImpl: fakeFetch(() => ({ ok: false, status: 502, json: async () => { throw new SyntaxError("not json"); } })) });
  await assert.rejects(html.health(), (e) => e.type === "BadResponse" && e.status === 502);
});

test("value and uncertainty share one unit", async () => {
  const { fmtQuantityWithUnc } = await import("../../frontend/scripts/format.js");
  assert.equal(fmtQuantityWithUnc("S", 27580, 960), `27.58 ± 0.96${NBSP}MeV·b`);
  assert.equal(fmtQuantityWithUnc("S", 55.2, 2.1), `55.2 ± 2.1${NBSP}keV·b`);
  assert.equal(fmtQuantityWithUnc("sigma", 0.0123, 0.0004), `12.3 ± 0.4${NBSP}mb`);
  assert.equal(fmtQuantityWithUnc("sigma", 5.02, null), `5.02${NBSP}b`);
});
