// End-to-end smoke test: drives a headless Chromium (Edge or Chrome) over the DevTools protocol
// against a running FusionML server and prints a JSON report. Used by tests/test_e2e_browser.py.
//
//   node tests/e2e/browser_smoke.mjs <browser executable> <app url> <output dir>

import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const [, , browserPath, appUrl, outDir] = process.argv;
mkdirSync(outDir, { recursive: true });
const appOrigin = new URL(appUrl).origin;
// Count only messages from the app itself: security software and extensions can inject their
// own scripts into every page, and their messages say nothing about this app.
const fromApp = (url) => !url || url.startsWith(appOrigin);
const ignoredForeign = [];
// During fault injection the browser logs the refused requests itself; those are expected.
let phase = "normal";
const expectedNetworkErrors = [];
const port = 9300 + Math.floor(Math.random() * 600);
// A fresh profile per run: a browser left over from an earlier run cannot lock it.
const profileDir = mkdtempSync(join(outDir, "profile-"));
const browser = spawn(
  browserPath,
  ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profileDir}`, "--window-size=1366,900",
   "--enable-unsafe-swiftshader", "--no-first-run", "--no-default-browser-check", "about:blank"],
  { stdio: "ignore" },
);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function getJson(url, init) {
  for (let i = 0; i < 75; i += 1) {
    try {
      const r = await fetch(url, init);
      if (r.ok) return await r.json();
    } catch { /* browser still starting */ }
    await sleep(200);
  }
  throw new Error(`no answer from ${url}`);
}

let socket;
let nextId = 0;
const pending = new Map();
const consoleErrors = [];
const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = ++nextId;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
async function evaluate(expression) {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(`page script failed: ${JSON.stringify(r.exceptionDetails).slice(0, 400)}`);
  return r.result.value;
}
async function screenshot(name, selector) {
  const clip = await evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return { x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height, scale: 1 }; })()`);
  const shot = await send("Page.captureScreenshot", { format: "png", clip, captureBeyondViewport: true });
  writeFileSync(join(outDir, `${name}.png`), Buffer.from(shot.data, "base64"));
}

// Close the browser over DevTools: on Windows the spawned executable can be a launcher that exits
// at once, so its process id does not lead to the real browser.
let browserSocketUrl = null;
async function closeBrowser() {
  if (browserSocketUrl) {
    await new Promise((resolve) => {
      const ws = new WebSocket(browserSocketUrl);
      const done = setTimeout(resolve, 3000);
      ws.addEventListener("open", () => ws.send(JSON.stringify({ id: 1, method: "Browser.close" })));
      ws.addEventListener("close", () => { clearTimeout(done); resolve(); });
      ws.addEventListener("error", () => { clearTimeout(done); resolve(); });
    });
  }
  // Fallback for a browser that never answered.
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(browser.pid), "/t", "/f"], { stdio: "ignore" });
  else browser.kill();
}

const report = {};
try {
  browserSocketUrl = (await getJson(`http://127.0.0.1:${port}/json/version`)).webSocketDebuggerUrl;
  const target = await getJson(`http://127.0.0.1:${port}/json/new?${appUrl}`, { method: "PUT" });
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => socket.addEventListener("open", r, { once: true }));
  socket.addEventListener("message", (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    }
    if (msg.method === "Fetch.requestPaused") {
      send("Fetch.failRequest", { requestId: msg.params.requestId, errorReason: "ConnectionFailed" }).catch(() => {});
      report.injectedFailures = (report.injectedFailures ?? 0) + 1;
      return;
    }
    const record = (url, text) => (fromApp(url) ? consoleErrors : ignoredForeign).push(text);
    if (msg.method === "Runtime.exceptionThrown") {
      const d = msg.params.exceptionDetails;
      record(d.url ?? d.stackTrace?.callFrames?.[0]?.url, d.exception?.description ?? d.text);
    }
    if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
      record(msg.params.stackTrace?.callFrames?.[0]?.url, msg.params.args.map((a) => a.value ?? a.description).join(" "));
    }
    if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error" && phase === "fault" && msg.params.entry.source === "network") {
      expectedNetworkErrors.push(msg.params.entry.text);
    } else if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
      record(msg.params.entry.url, `${msg.params.entry.source}: ${msg.params.entry.text} ${msg.params.entry.url ?? ""}`);
    }
  });
  await send("Runtime.enable");
  await send("Log.enable");
  await send("Page.enable");
  await send("Page.reload", { ignoreCache: true });

  Object.assign(
    report,
    await evaluate(`(async () => {
      const wait = (ms) => new Promise(r => setTimeout(r, ms));
      const until = async (fn, ms = 20000) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { try { if (fn()) return true; } catch {} await wait(100); } return false; };
      const $ = (id) => document.getElementById(id);
      const out = {};
      out.loaded = await until(() => document.querySelectorAll('.preset').length > 0 && document.querySelector('#graph-area .main-svg') && $('ml-result').innerText.includes('S-factor'));
      out.status = $('backend-status').textContent;
      out.presets = document.querySelectorAll('.preset').length;
      out.notation = $('reaction-notation').textContent;
      out.scienceHasQ = $('science-body').innerText.includes('Q-value');
      const st = $('viz-stage');
      out.viz = st.fusionScene ? 'webgl' : (st.dataset.fallback ?? 'none');
      const gd = $('graph-area');
      out.traces = (gd.data ?? []).map(t => t.name).filter(Boolean);
      out.yTitle = gd.layout?.yaxis?.title?.text;
      out.predictionShown = $('ml-result').innerText.includes('S-factor');
      out.starOnGraph = out.traces.some(n => n.startsWith('Your prediction'));
      // Animation reaches the products phase.
      $('btn-play').click();
      out.reachedProducts = await until(() => st.dataset.phase === 'products', 9000);
      $('btn-reset').click();
      // Cross-section view.
      document.querySelector('input[name="quantity"][value="sigma"]').click();
      out.sigmaAxis = await until(() => /Cross-section/.test(gd.layout?.yaxis?.title?.text ?? ''), 10000);
      // Another reaction updates every panel.
      [...document.querySelectorAll('.preset')].find(b => b.dataset.id === 'd3he').click();
      out.d3he = await until(() => $('reaction-notation').textContent === '³He(d,p)⁴He' && /³He\\(d,p\\)⁴He/.test($('graph-summary').innerText) && st.fusionScene?.config?.target?.notation === '³He', 15000);
      // Out-of-domain request is refused, not answered.
      $('inp-energy').value = '5'; $('predict-form').requestSubmit();
      out.refused = await until(() => $('ml-result').innerText.toUpperCase().includes('OUTSIDE VALIDATED DOMAIN'), 8000);
      $('inp-energy').value = '50'; $('predict-form').requestSubmit();
      await until(() => $('ml-result').innerText.includes('S-factor'), 8000);
      return out;
    })()`),
  );
  await screenshot("graph", "#panel-graph");
  report.chartFits = await evaluate(`(() => { const a = document.getElementById("graph-area"); const svg = a.querySelector(".main-svg"); return { container: a.clientWidth, svg: svg ? Math.round(svg.getBoundingClientRect().width) : null }; })()`);
  // Shaded strips sit inside the plot and end exactly at the training-window edges (checks the
  // renderer's units for shapes on log axes, which unit tests cannot).
  report.shading = await evaluate(`(() => {
    const gd = document.getElementById("graph-area");
    const fl = gd._fullLayout, xa = fl.xaxis, left = gd.getBoundingClientRect().x + fl._size.l;
    const rects = [...gd.querySelectorAll(".shapelayer path")].map((p) => p.getBoundingClientRect());
    const px = (keV) => left + xa.l2p(Math.log10(keV));
    const [screening, breakup] = gd.layout.shapes;
    return {
      count: rects.length,
      insidePlot: rects.every((r) => r.left >= left - 1 && r.right <= left + fl._size.w + 1),
      edgesMatch: Math.abs(rects[0].right - px(screening.x1)) < 1.5 && Math.abs(rects[1].left - px(breakup.x0)) < 1.5,
    };
  })()`);
  // PNG export: the toolbar button exists, and the exported figure (with its legend) renders.
  const exported = await evaluate(`(async () => {
    const gd = document.getElementById("graph-area");
    const { exportFigure } = await import("./scripts/charts.js");
    const url = await Plotly.toImage(exportFigure(gd.data, gd.layout), { format: "png", width: 900, height: 600 });
    return { button: !!gd.querySelector('.modebar-btn[data-title="Download PNG (with legend)"]'), url };
  })()`);
  report.exportButton = exported.button;
  report.exportPng = exported.url.startsWith("data:image/png;base64,");
  if (report.exportPng) writeFileSync(join(outDir, "export.png"), Buffer.from(exported.url.split(",")[1], "base64"));
  await screenshot("visualization", "#panel-visualization");
  await send("Emulation.setDeviceMetricsOverride", { width: 375, height: 812, deviceScaleFactor: 2, mobile: true });
  await sleep(1500);
  report.mobile = await evaluate(`({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth })`);
  await screenshot("mobile-graph", "#panel-graph");
  await send("Emulation.clearDeviceMetricsOverride");

  // Accessibility and markup audit of the live page.
  report.audit = await evaluate(`(() => {
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    const refs = (e, a) => (e.getAttribute(a) || "").split(/\\s+/).filter(Boolean);
    const named = (e) => Boolean((e.getAttribute("aria-label") || e.labels?.[0]?.textContent || e.textContent || e.title
      || refs(e, "aria-labelledby").map((id) => document.getElementById(id)?.textContent).join("") || "").trim());
    const controls = [...document.querySelectorAll("button, input, select, textarea, a[href]")].filter((e) => e.type !== "hidden");
    return {
      duplicateIds: ids.filter((id, i) => ids.indexOf(id) !== i),
      unnamedControls: controls.filter((e) => !named(e)).map((e) => e.outerHTML.slice(0, 90)),
      imagesWithoutAlt: document.querySelectorAll("img:not([alt])").length,
      danglingReferences: [...document.querySelectorAll("[aria-describedby], [aria-labelledby], [aria-controls], label[for]")]
        .flatMap((e) => [...refs(e, "aria-describedby"), ...refs(e, "aria-labelledby"), ...refs(e, "aria-controls"), ...(e.htmlFor ? [e.htmlFor] : [])])
        .filter((id) => !document.getElementById(id)),
      lang: document.documentElement.lang,
    };
  })()`);

  // Rapid switching: only the last selection may end up on screen.
  report.rapid = await evaluate(`(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const $ = (id) => document.getElementById(id);
    const pick = (id) => [...document.querySelectorAll(".preset")].find((b) => b.dataset.id === id).click();
    for (const id of ["dt", "dd_n", "p11b", "d3he", "tt", "dt", "dd_p"]) { pick(id); await wait(25); }
    const t0 = performance.now();
    while (performance.now() - t0 < 20000 && (document.querySelector(".is-stale") || !$("ml-result").innerText.includes("S-factor"))) await wait(100);
    const st = $("viz-stage");
    return {
      settled: !document.querySelector(".is-stale"),
      notation: $("reaction-notation").textContent,
      graph: /²H\\(d,p\\)³H/.test($("graph-summary").innerText),
      vizTarget: st.fusionScene?.config?.target?.notation ?? null,
      prediction: $("ml-result").innerText.includes("S-factor"),
    };
  })()`);

  // Fault injection: every ML request fails at the network level. The ML and graph panels must say
  // so; the physics panel, which needs no ML, must keep working. Then the app must recover.
  phase = "fault";
  await send("Fetch.enable", { patterns: [{ urlPattern: "*/api/ml/*" }] });
  report.fault = await evaluate(`(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const until = async (fn, ms = 15000) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await wait(100); } return false; };
    const $ = (id) => document.getElementById(id);
    [...document.querySelectorAll(".preset")].find((b) => b.dataset.id === "dt").click();
    return {
      mlError: await until(() => $("ml-result").innerText.includes("Prediction unavailable")),
      graphError: await until(() => $("graph-summary").innerText.includes("Graph data unavailable")),
      physicsStillWorks: await until(() => $("science-body").innerText.includes("Q-value") && $("reaction-notation").textContent === "³H(d,n)⁴He"),
      noStaleLeft: await until(() => !document.querySelector(".is-stale")),
    };
  })()`);
  await send("Fetch.disable");
  phase = "normal";
  report.recovered = await evaluate(`(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const $ = (id) => document.getElementById(id);
    [...document.querySelectorAll(".preset")].find((b) => b.dataset.id === "d3he").click();
    const t0 = performance.now();
    while (performance.now() - t0 < 15000 && !($("ml-result").innerText.includes("S-factor") && document.querySelector("#graph-area .main-svg") && !document.querySelector(".is-stale"))) await wait(100);
    return $("ml-result").innerText.includes("S-factor") && Boolean(document.querySelector("#graph-area .main-svg")) && /³He\\(d,p\\)⁴He/.test($("graph-summary").innerText);
  })()`);
} catch (err) {
  report.error = String(err?.stack ?? err);
} finally {
  report.consoleErrors = consoleErrors;
  report.expectedNetworkErrors = expectedNetworkErrors.length;
  report.ignoredForeignMessages = ignoredForeign.length;
  console.log(JSON.stringify(report));
  try { socket?.close(); } catch { /* ignore */ }
  await closeBrowser();
  await sleep(500);
  try { rmSync(profileDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }); } catch { /* best effort */ }
}
