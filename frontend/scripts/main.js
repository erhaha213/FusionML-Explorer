// Application controller: loads catalogs, keeps panels in sync with the selected reaction, and
// guarantees that stale responses never overwrite newer results.

import { api } from "./api.js";
import { renderChart } from "./charts.js";
import { initReactionSelector, initVisualControls } from "./controls.js";
import { el, errorBox, kv, loading, message, setStale, show } from "./dom.js";
import { fmt } from "./format.js";
import {
  renderBackendStatus,
  renderComparison,
  renderEnergyHint,
  renderGraphSummary,
  renderModelCard,
  renderPrediction,
  renderReactionDisplay,
  renderScenePreview,
  renderScience,
  renderSources,
  renderVizSummary,
} from "./panels.js";
import { createRequestTracker, debounce, setPath } from "./state.js";

const $ = (id) => document.getElementById(id);
const tracker = createRequestTracker();
const reducedMotion = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** The WebGL scene (visualization.js), or null when the static SVG drawing is used instead. */
let viz = null;

async function startVisualization() {
  const stage = $("viz-stage");
  try {
    const module = await import("./visualization.js");
    if (!module.webglAvailable()) throw new Error("WebGL is not available in this browser.");
    viz = new module.FusionScene(stage);
  } catch (err) {
    viz = null;
    stage.dataset.fallback = "svg";
    $("viz-hint").hidden = true;
    stage.dataset.fallbackReason = err?.message ?? String(err);
  }
}

function drawScene() {
  if (viz) {
    viz.apply(state.scene);
    return;
  }
  renderScenePreview($("viz-stage"), state.scene);
  const reason = $("viz-stage").dataset.fallbackReason;
  if (reason) $("viz-stage").append(Object.assign(document.createElement("p"), { className: "viz-fallback-note", textContent: `Static drawing shown: ${reason}` }));
}

document.addEventListener("fusionml:webgl-lost", () => {
  viz?.dispose();
  viz = null;
  $("viz-stage").dataset.fallbackReason = "the 3D view lost its graphics context.";
  if (state.scene) drawScene();
});

const state = {
  reactions: [],
  modelInfo: null,
  selection: null,
  catalog: null, // catalog reaction for the selection (preset, or a custom channel that matches one)
  config: null,
  scene: null,
  prediction: null,
  plot: null,
};

const panels = {
  science: $("panel-science"),
  ml: $("panel-ml"),
  graph: $("panel-graph"),
  viz: $("panel-visualization"),
};

// ------------------------------------------------------------------------------------ selection

async function onSelect(selection) {
  state.selection = selection;
  state.catalog = selection.reactionId ? state.reactions.find((r) => r.id === selection.reactionId) : null;
  state.prediction = null;
  state.plot = null;
  Object.values(panels).forEach((p) => setStale(p, true));
  renderReactionDisplay({ selection, catalog: state.catalog });
  await Promise.all([refreshScience(), refreshScene()]);
  // A custom channel can match a catalog reaction; the ML and graph panels then use it.
  await Promise.all([refreshGraph(), refreshPrediction()]);
}

async function refreshScience() {
  const sel = state.selection;
  const token = tracker.begin("science");
  try {
    const [analysis, nuclide] = await Promise.all([
      api.analyseReaction({ target: sel.target, projectile: sel.projectile, products: sel.products ?? undefined }),
      api.nuclide(sel.target),
    ]);
    if (!tracker.isCurrent("science", token)) return;
    if (!state.catalog && analysis.catalog_reaction_id) state.catalog = state.reactions.find((r) => r.id === analysis.catalog_reaction_id) ?? null;
    renderReactionDisplay({ analysis, selection: sel, catalog: state.catalog });
    renderScience($("science-body"), { analysis, nuclide });
    viz?.setProducts(analysis.products ?? []);
  } catch (err) {
    if (tracker.isCurrent("science", token)) show($("science-body"), errorBox(err, "Could not calculate reaction properties"));
  } finally {
    if (tracker.isCurrent("science", token)) setStale(panels.science, false);
  }
}

// ------------------------------------------------------------------------------------ prediction

function domainFor(reactionId) {
  return state.modelInfo?.supported_reactions.find((r) => r.reaction_id === reactionId) ?? null;
}

async function refreshPrediction() {
  const token = tracker.begin("predict");
  const cr = state.catalog;
  const out = $("ml-result");
  const button = $("btn-predict");
  renderEnergyHint($("energy-hint"), cr?.ml_supported ? domainFor(cr.id) : null);
  if (!cr) {
    show(out, message("info", "No model for custom reactions", "ML predictions exist only for the curated reactions D–T, D–D (both branches) and D–³He. Choose one of them, or a channel that matches one."));
    button.disabled = true;
    setStale(panels.ml, false);
    return;
  }
  button.disabled = false;
  const energy = Number($("inp-energy").value);
  if (!(energy > 0)) {
    show(out, message("warn", "Enter an energy", "The energy must be a positive number in keV."));
    setStale(panels.ml, false);
    return;
  }
  show(out, loading("Predicting…"));
  try {
    const result = await api.predict({ reaction_id: cr.id, energy_keV: energy, frame: $("sel-frame").value });
    if (!tracker.isCurrent("predict", token)) return;
    state.prediction = result;
    renderPrediction(out, result);
    renderComparison($("ml-comparison"), { result: state.prediction, plot: state.plot });
    drawChart(); // show the new prediction as a star on the graph
  } catch (err) {
    if (tracker.isCurrent("predict", token)) show(out, errorBox(err, "Prediction unavailable"));
  } finally {
    if (tracker.isCurrent("predict", token)) setStale(panels.ml, false);
  }
}

// ------------------------------------------------------------------------------------ graph data

function graphRequest() {
  const quantity = document.querySelector('input[name="quantity"]:checked').value;
  return {
    reaction_id: state.catalog?.id,
    quantity,
    include_experimental: $("layer-experimental").checked,
    include_endf: $("layer-endf").checked,
    include_ml: $("layer-ml").checked,
    include_outside_window: $("layer-outside").checked,
  };
}

function showPointDetails(point) {
  const box = $("graph-point");
  if (point.kind === "ml") {
    // Clicking the ML curve predicts at that energy (centre-of-mass frame).
    $("inp-energy").value = String(Number(point.x.toPrecision(4)));
    $("sel-frame").value = "cm";
    setStale(panels.ml, true);
    refreshPrediction();
    show(box, el("span", { text: `Predicting at E_cm = ${fmt(point.x, 4)} keV. See the ML prediction panel.` }));
    return;
  }
  const [label, entryId, reportedAs, uncertainty, windowMembership] = point.info;
  const entry = entryId.split("-")[0];
  const unit = state.plot?.axes.y.unit ?? "";
  show(
    box,
    el("strong", { text: `${label} · measured` }),
    kv([
      ["EXFOR data set", el("a", { href: `https://nds.iaea.org/EXFOR/${entry}`, target: "_blank", rel: "noopener", text: entryId })],
      ["E_cm", `${fmt(point.x, 5)} keV`],
      [state.plot?.quantity === "S" ? "S" : "σ", `${fmt(point.y, 5)} ${unit} ${uncertainty}`],
      ["Reported as", reportedAs],
      ["Training window", windowMembership === "inside" ? "inside (used for training)" : "outside (shown only)"],
    ]),
  );
}

async function drawChart() {
  const area = $("graph-area");
  if (!state.plot) return;
  const token = tracker.begin("chart");
  try {
    const drawn = await renderChart(area, state.plot, { prediction: state.prediction, onPoint: showPointDetails });
    if (!tracker.isCurrent("chart", token)) return;
    $("graph-hint").hidden = !drawn;
  } catch (err) {
    if (tracker.isCurrent("chart", token)) {
      area.hidden = false;
      show(area, errorBox(err, "Chart unavailable; the data table below still lists every point"));
    }
  }
}

async function refreshGraph() {
  const token = tracker.begin("graph");
  const summary = $("graph-summary");
  show($("graph-point"));
  if (!state.catalog) {
    state.plot = null;
    window.Plotly?.purge($("graph-area"));
    show($("graph-area")).hidden = true;
    $("graph-hint").hidden = true;
    show(summary, message("info", "No curated data for this reaction", "Measured, evaluated and ML layers are available for the curated reactions."));
    setStale(panels.graph, false);
    return;
  }
  show(summary, loading("Loading measured, evaluated and ML data…"));
  try {
    const plot = await api.plotData(graphRequest());
    if (!tracker.isCurrent("graph", token)) return;
    state.plot = plot;
    renderGraphSummary(summary, plot);
    renderComparison($("ml-comparison"), { result: state.prediction, plot });
    await drawChart();
    document.dispatchEvent(new CustomEvent("fusionml:plot-data", { detail: plot }));
  } catch (err) {
    if (tracker.isCurrent("graph", token)) show(summary, errorBox(err, "Graph data unavailable"));
  } finally {
    if (tracker.isCurrent("graph", token)) setStale(panels.graph, false);
  }
}

// ------------------------------------------------------------------------------------ visualization config

let visualControls = null;

// Every local change to the visual configuration bumps this revision. A server reply is adopted
// only if nothing changed locally while it was in flight; otherwise a newer push is already
// scheduled, and adopting the older echo would silently undo the user's latest edits.
let configRevision = 0;

function updateConfig(change) {
  state.config = change(state.config);
  configRevision += 1;
}

async function pushConfig() {
  const token = tracker.begin("config");
  const revision = configRevision;
  const status = $("config-status");
  status.textContent = "Saving…";
  try {
    const response = await api.putConfig(state.config);
    if (!tracker.isCurrent("config", token) || revision !== configRevision) return;
    state.config = response.configuration;
    state.scene = response.scene;
    renderVizSummary($("viz-summary"), state.scene, state.config.animation_state);
    drawScene();
    $("anim-state").textContent = `Animation: ${state.config.animation_state}`;
    status.textContent = "Saved";
    document.dispatchEvent(new CustomEvent("fusionml:scene", { detail: { scene: state.scene, config: state.config } }));
  } catch (err) {
    if (tracker.isCurrent("config", token)) {
      status.textContent = "";
      show($("viz-summary"), errorBox(err, "Visualization settings rejected"));
    }
  } finally {
    if (tracker.isCurrent("config", token) && revision === configRevision) setStale(panels.viz, false);
  }
}
const pushConfigSoon = debounce(pushConfig, 250);

async function refreshScene() {
  const sel = state.selection;
  const keepTargetColor = state.config?.target?.nuclide === sel.target ? state.config.target.color : null;
  updateConfig((c) => setPath(setPath(setPath(c, "target.nuclide", sel.target), "beam.particle", particleCode(sel.projectile)), "target.color", keepTargetColor));
  pushConfigSoon.cancel();
  await pushConfig();
  visualControls?.apply(state.config, state.scene?.target.color);
}

function particleCode(token) {
  // Catalog reactions name the projectile by nuclide label (e.g. H-2); the visual config wants the particle code.
  const map = { "H-1": "p", "H-2": "d", "H-3": "t", "He-3": "h", "He-4": "a", n: "n", g: "g" };
  return map[token] ?? token;
}

function setAnimation(stateName) {
  viz?.setState(stateName); // respond at once; the server copy follows
  updateConfig((c) => setPath(c, "animation_state", stateName));
  pushConfigSoon.cancel();
  pushConfig();
}

// ------------------------------------------------------------------------------------ boot

async function boot() {
  const chip = $("backend-status");
  try {
    renderBackendStatus(chip, await api.health());
  } catch (err) {
    renderBackendStatus(chip, null, err);
    show($("preset-list"), errorBox(err, "Backend unreachable"));
    return;
  }

  let catalogs;
  try {
    const [reactions, particles, elements, config] = await Promise.all([api.reactions(), api.particles(), api.elements(), api.getConfig()]);
    catalogs = { reactions, particles, elements };
    state.reactions = reactions;
    // Never start moving on page load for users who prefer reduced motion; Play still works.
    state.config = reducedMotion && config.animation_state === "playing" ? setPath(config, "animation_state", "paused") : config;
  } catch (err) {
    show($("preset-list"), errorBox(err, "Catalogs unavailable"));
    return;
  }

  try {
    state.modelInfo = await api.modelInfo();
    renderModelCard($("model-card-body"), state.modelInfo);
  } catch (err) {
    renderModelCard($("model-card-body"), null, err);
  }

  visualControls = initVisualControls($("controls-form"), (path, value) => {
    updateConfig((c) => setPath(c, path, value));
    setStale(panels.viz, true);
    pushConfigSoon();
  });
  $("btn-reset-visual").addEventListener("click", async () => {
    const { target, beam } = state.config;
    updateConfig(() => ({ target: { nuclide: target.nuclide }, beam: { particle: beam.particle } }));
    pushConfigSoon.cancel();
    await pushConfig();
    visualControls.apply(state.config, state.scene?.target.color);
  });
  $("btn-play").addEventListener("click", () => setAnimation("playing"));
  $("btn-pause").addEventListener("click", () => setAnimation("paused"));
  $("btn-reset").addEventListener("click", () => setAnimation("stopped"));

  $("predict-form").addEventListener("submit", (e) => {
    e.preventDefault();
    setStale(panels.ml, true);
    refreshPrediction();
  });
  $("sel-frame").addEventListener("change", () => refreshPrediction());
  for (const input of document.querySelectorAll('input[name="quantity"], #panel-graph .layer-toggles input')) {
    input.addEventListener("change", () => {
      setStale(panels.graph, true);
      refreshGraph();
    });
  }

  await startVisualization();
  const selector = initReactionSelector({ ...catalogs, onSelect });
  const first = catalogs.reactions.find((r) => r.ml_supported) ?? catalogs.reactions[0];
  if (first) selector.selectPreset(first.id);

  Promise.all([api.dataSources(), api.dataAvailable().catch(() => null)])
    .then(([sources, available]) => renderSources($("sources-body"), sources, available))
    .catch((err) => renderSources($("sources-body"), null, null, err));
}

boot();
