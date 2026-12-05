// Unit tests for the pure figure builder. Run: node --test tests/frontend
import assert from "node:assert/strict";
import { test } from "node:test";

import { buildFigure, energyRange, exportFigure } from "../../frontend/scripts/charts.js";

function samplePlot(overrides = {}) {
  return {
    reaction_id: "dt",
    notation: "³H(d,n)⁴He",
    quantity: "S",
    axes: { x: { label: "E", unit: "keV", scale: "log" }, y: { label: "S", unit: "keV·b", scale: "log" } },
    training_window_keV: [10, 2224.6],
    layers: {
      experimental: {
        available: true,
        series: [
          { label: "A (1950)", exfor_entry_id: "C0001-002-0", reported_quantity: "SIG", exfor_url: "u", points: [
            { E_cm_keV: 5, dE_cm_keV: null, value: 20000, uncertainty: null, in_training_window: false },
            { E_cm_keV: 50, dE_cm_keV: 0.5, value: 27000, uncertainty: 900, in_training_window: true },
            { E_cm_keV: 80, dE_cm_keV: null, value: null, uncertainty: null, in_training_window: true },
          ] },
        ],
      },
      endf: { available: true, mat: 131, mt: 50, E_cm_keV: [0.1, 1, 50, 100000], values: [1, 2, 27100, 5] },
      ml: {
        available: true, label: "ML (GP)", E_cm_keV: [10.4, 100, 2098], values: [21000, 15000, 900], status: ["ok", "sparse_data", "ok"],
        bands: { "0.68": { lower: [1, 1, 1], upper: [2, 2, 2], half_width_dex: 0.05 }, "0.90": { lower: [1, 1, 1], upper: [3, 3, 3], half_width_dex: 0.1 } },
      },
    },
    ...overrides,
  };
}

test("energy range covers data, ML curve and training window with margin", () => {
  const [lo, hi] = energyRange(samplePlot());
  assert.ok(Math.abs(lo - 5 / 1.4) < 1e-9);
  assert.ok(Math.abs(hi - 2224.6 * 1.4) < 1e-9);
});

test("figure has separate, labelled layers and log axes", () => {
  const fig = buildFigure(samplePlot());
  const names = fig.data.filter((t) => t.name).map((t) => t.name);
  assert.deepEqual(names, ["ML 90 % interval", "ML 68 % interval", "ML prediction", "ENDF/B-VIII.0 (evaluated)", "Measured (EXFOR)", "Measured, outside window"]);
  assert.equal(fig.layout.xaxis.type, "log");
  assert.equal(fig.layout.yaxis.type, "log");
  assert.match(fig.layout.yaxis.title.text, /keV·b/);
  assert.equal(fig.export.filename, "fusionml_dt_S-factor");
});

test("legend is off on screen (the panel has its own key) and on in the PNG export", () => {
  const fig = buildFigure(samplePlot());
  assert.equal(fig.layout.showlegend, false);
  assert.ok(fig.config.modeBarButtonsToRemove.includes("toImage")); // replaced by the legend-bearing export
  const out = exportFigure(fig.data, fig.layout);
  assert.equal(out.layout.showlegend, true);
  assert.equal(out.layout.legend.orientation, "h");
  assert.ok(out.layout.margin.t > fig.layout.margin.t);
  assert.notEqual(out.layout.paper_bgcolor, "rgba(0,0,0,0)"); // readable outside the dark page
  assert.equal(fig.layout.showlegend, false); // the on-screen layout is not modified
  assert.deepEqual(out.layout.shapes, fig.layout.shapes);
});

test("invalid points are dropped and error bars follow stated uncertainties", () => {
  const fig = buildFigure(samplePlot());
  const inside = fig.data.find((t) => t.name === "Measured (EXFOR)");
  assert.deepEqual(inside.x, [50]);
  assert.deepEqual(inside.error_y.array, [900]);
  const outside = fig.data.find((t) => t.name === "Measured, outside window");
  assert.deepEqual(outside.error_y.array, [null]);
  assert.equal(outside.marker.symbol, "circle-open");
  assert.equal(outside.marker.color, "#f59e0b"); // open symbols are drawn in marker.color
});

test("ENDF is clipped to the plotted range; ML is never extended", () => {
  const fig = buildFigure(samplePlot());
  const endf = fig.data.find((t) => t.legendgroup === "endf");
  assert.deepEqual(endf.x, [50]);
  const ml = fig.data.find((t) => t.name === "ML prediction");
  assert.match(ml.hovertemplate, /ML \(GP\)/); // full model name stays in the tooltip
  assert.deepEqual(ml.x, [10.4, 100, 2098]);
  assert.match(ml.customdata[1], /sparse/);
});

test("energies outside the training window are shaded (shapes in keV, labels in log10)", () => {
  const fig = buildFigure(samplePlot());
  const [lo, hi] = energyRange(samplePlot());
  // Plotly places shapes on a log axis in data units and annotations in log10 units.
  assert.deepEqual(fig.layout.shapes.map((sh) => [sh.x0, sh.x1]), [[lo, 10], [2224.6, hi]]);
  assert.ok(Math.abs(fig.layout.annotations[0].x - (Math.log10(lo) + 1) / 2) < 1e-12);
  assert.ok(Math.abs(fig.layout.annotations[1].x - (Math.log10(2224.6) + Math.log10(hi)) / 2) < 1e-12);
  // Labels sit just above the plot area, where they cannot cover ticks or data.
  assert.deepEqual(fig.layout.annotations.map((a) => [a.text, a.y, a.yanchor]), [["screening", 1, "bottom"], ["above breakup", 1, "bottom"]]);
});

test("prediction marker only for the same reaction, with an asymmetric 90 % interval", () => {
  const prediction = {
    reaction_id: "dt", E_cm_keV: 50, prediction: { S_keVb: 27000, sigma_b: 4.2 },
    uncertainty: { available: true, intervals: { "0.90": { S_keVb: [21000, 35000], sigma_b: [3.3, 5.4] } } },
  };
  const star = buildFigure(samplePlot(), { prediction }).data.find((t) => t.name?.startsWith("Your prediction"));
  assert.deepEqual(star.error_y.array, [8000]);
  assert.deepEqual(star.error_y.arrayminus, [6000]);
  assert.equal(buildFigure(samplePlot(), { prediction: { ...prediction, reaction_id: "d3he" } }).data.find((t) => t.name?.startsWith("Your")), undefined);
});

test("nothing measured or predicted gives no figure", () => {
  const empty = samplePlot({ layers: { experimental: { available: false, series: [] }, endf: { available: false }, ml: { available: false } }, training_window_keV: null });
  assert.equal(buildFigure(empty), null);
});
