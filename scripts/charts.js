// Scientific graph: measured (EXFOR), evaluated (ENDF/B-VIII.0) and ML layers on log–log axes.
//
// buildFigure() is pure (plot data → Plotly figure) and unit-tested in Node. renderChart() loads
// the vendored Plotly bundle on first use and draws the figure.
//
// Rules: layers keep their own colour and legend entry, so measured, evaluated and predicted data
// are never confused. On screen the legend is the panel's own HTML key (it wraps on narrow
// screens); the PNG export adds Plotly's legend so a saved figure stands on its own. The ML curve covers only the energy range of its training data; there is
// no extrapolation. Energies outside the training window are shaded and labelled.

export const COLORS = {
  exp: "#f59e0b",
  endf: "#a78bfa",
  ml: "#22d3ee",
  prediction: "#ffffff",
  text: "#e6edf7",
  muted: "#a3b3cb",
  grid: "#24324f",
  plotBg: "#0b1220",
  paper: "#111a2e",
  shade: "rgba(248, 113, 113, 0.08)",
};

const BAND_FILL = { "0.90": "rgba(34, 211, 238, 0.10)", "0.68": "rgba(34, 211, 238, 0.20)" };
const log10 = Math.log10;
const finite = (x) => typeof x === "number" && Number.isFinite(x);

function experimentalPoints(layer) {
  const points = [];
  for (const s of layer?.series ?? []) {
    for (const p of s.points) {
      if (!finite(p.E_cm_keV) || !finite(p.value) || p.value <= 0) continue;
      points.push({ ...p, series: s });
    }
  }
  return points;
}

/** x-axis range [min, max] in keV covering measured data, ML curve and training window, with margin. */
export function energyRange(plot) {
  const xs = experimentalPoints(plot.layers.experimental).map((p) => p.E_cm_keV);
  if (plot.layers.ml?.available) xs.push(...plot.layers.ml.E_cm_keV.filter(finite));
  if (plot.training_window_keV) xs.push(...plot.training_window_keV);
  if (!xs.length && plot.layers.endf?.available) xs.push(...plot.layers.endf.E_cm_keV.filter(finite));
  if (!xs.length) return null;
  return [Math.min(...xs) / 1.4, Math.max(...xs) * 1.4];
}

function experimentalTrace(points, quantityLabel, unit, inside) {
  const sel = points.filter((p) => p.in_training_window === inside);
  if (!sel.length) return null;
  return {
    type: "scatter",
    mode: "markers",
    name: inside ? "Measured (EXFOR)" : "Measured, outside window",
    legendgroup: "exp",
    x: sel.map((p) => p.E_cm_keV),
    y: sel.map((p) => p.value),
    error_y: { type: "data", array: sel.map((p) => (finite(p.uncertainty) ? p.uncertainty : null)), visible: true, color: COLORS.exp, thickness: 1, width: 0 },
    error_x: { type: "data", array: sel.map((p) => (finite(p.dE_cm_keV) ? p.dE_cm_keV : null)), visible: true, color: COLORS.exp, thickness: 1, width: 0 },
    marker: inside
      ? { color: COLORS.exp, size: 6, opacity: 0.85, line: { width: 0 } }
      : { color: COLORS.exp, size: 6, line: { width: 1.3 }, symbol: "circle-open" }, // open symbols are stroked in marker.color
    customdata: sel.map((p) => [
      p.series.label,
      p.series.exfor_entry_id,
      p.series.reported_quantity === "SFC" ? "S-factor" : "cross-section",
      finite(p.uncertainty) ? `± ${p.uncertainty.toPrecision(2)} ${unit}` : "no stated uncertainty",
      inside ? "inside" : "outside",
    ]),
    hovertemplate:
      `<b>%{customdata[0]}</b> · EXFOR %{customdata[1]}<br>E_cm = %{x:.4~g} keV<br>${quantityLabel} = %{y:.4~g} ${unit} %{customdata[3]}` +
      "<br>reported as %{customdata[2]} · %{customdata[4]} training window<extra>measured</extra>",
  };
}

/**
 * Build a Plotly figure from the backend's /api/ml/plot-data response.
 * `prediction` is the /api/ml/predict response for the same reaction, or null.
 * Returns null if there is nothing measured or predicted to show.
 */
export function buildFigure(plot, { prediction = null } = {}) {
  const isS = plot.quantity === "S";
  const unit = plot.axes.y.unit;
  const quantityLabel = isS ? "S" : "σ";
  const range = energyRange(plot);
  if (!range) return null;
  const [xmin, xmax] = range;
  const data = [];
  const { experimental, endf, ml } = plot.layers;

  if (ml?.available) {
    for (const level of ["0.90", "0.68"]) {
      const band = ml.bands?.[level];
      if (!band) continue;
      const pct = Math.round(Number(level) * 100);
      data.push(
        { type: "scatter", mode: "lines", x: ml.E_cm_keV, y: band.lower, line: { width: 0 }, hoverinfo: "skip", showlegend: false, legendgroup: `ml-${level}` },
        {
          type: "scatter", mode: "lines", x: ml.E_cm_keV, y: band.upper, fill: "tonexty", fillcolor: BAND_FILL[level], line: { width: 0 },
          name: `ML ${pct} % interval`, legendgroup: `ml-${level}`, hoverinfo: "skip",
        },
      );
    }
    data.push({
      type: "scatter",
      mode: "lines",
      name: "ML prediction",
      legendgroup: "ml",
      x: ml.E_cm_keV,
      y: ml.values,
      line: { color: COLORS.ml, width: 2.5 },
      customdata: ml.status.map((s) => (s === "sparse_data" ? "sparse training data here" : "inside validated domain")),
      hovertemplate: `<b>${ml.label}</b><br>E_cm = %{x:.4~g} keV<br>${quantityLabel} = %{y:.4~g} ${unit}<br>%{customdata}<br><i>click to predict here</i><extra>ML</extra>`,
    });
  }

  if (endf?.available) {
    const keep = endf.E_cm_keV.map((x, i) => finite(x) && finite(endf.values[i]) && x >= xmin && x <= xmax);
    data.push({
      type: "scatter",
      mode: "lines",
      name: "ENDF/B-VIII.0 (evaluated)",
      legendgroup: "endf",
      x: endf.E_cm_keV.filter((_, i) => keep[i]),
      y: endf.values.filter((_, i) => keep[i]),
      line: { color: COLORS.endf, width: 2, dash: "dash" },
      hovertemplate: `<b>ENDF/B-VIII.0</b> MAT ${endf.mat} MT ${endf.mt}<br>E_cm = %{x:.4~g} keV<br>${quantityLabel} = %{y:.4~g} ${unit}<extra>evaluated</extra>`,
    });
  }

  const points = experimentalPoints(experimental);
  for (const inside of [true, false]) {
    const trace = experimentalTrace(points, quantityLabel, unit, inside);
    if (trace) data.push(trace);
  }

  const p = prediction?.prediction;
  if (p && prediction.reaction_id === plot.reaction_id) {
    const y = isS ? p.S_keVb : p.sigma_b;
    const interval = prediction.uncertainty?.available ? prediction.uncertainty.intervals["0.90"] : null;
    const [lo, hi] = interval ? (isS ? interval.S_keVb : interval.sigma_b) : [null, null];
    data.push({
      type: "scatter",
      mode: "markers",
      name: "Your prediction",
      x: [prediction.E_cm_keV],
      y: [y],
      marker: { symbol: "star", size: 15, color: COLORS.prediction, line: { color: COLORS.ml, width: 2 } },
      error_y: interval ? { type: "data", symmetric: false, array: [hi - y], arrayminus: [y - lo], color: COLORS.prediction, thickness: 1.5, width: 6 } : undefined,
      hovertemplate: `<b>Your prediction</b><br>E_cm = %{x:.4~g} keV<br>${quantityLabel} = %{y:.4~g} ${unit}<extra>ML</extra>`,
    });
  }

  if (!data.some((t) => t.name && (t.legendgroup === "exp" || t.legendgroup === "ml"))) return null;

  // Shade energies outside the ML training window. On log axes, shapes take x in data units (keV)
  // but annotations take log10(x).
  const shapes = [];
  const annotations = [];
  const shade = (x0, x1, text) => {
    if (!(x1 > x0)) return;
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0, x1, y0: 0, y1: 1, fillcolor: COLORS.shade, line: { width: 0 }, layer: "below" });
    // Label in the top margin, above the strip, so it never covers tick labels or data.
    annotations.push({ xref: "x", yref: "paper", x: (log10(x0) + log10(x1)) / 2, y: 1, yanchor: "bottom", text, showarrow: false, font: { size: 10, color: COLORS.muted } });
  };
  if (plot.training_window_keV) {
    const [wmin, wmax] = plot.training_window_keV;
    shade(xmin, Math.min(wmin, xmax), "screening");
    shade(Math.max(wmax, xmin), xmax, "above breakup");
  }

  const axis = (title) => ({
    type: "log",
    title: { text: title, font: { size: 13, color: COLORS.muted } },
    gridcolor: COLORS.grid,
    linecolor: COLORS.grid,
    zeroline: false,
    exponentformat: "power",
    tickfont: { color: COLORS.muted, size: 11 },
  });
  return {
    data,
    layout: {
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: COLORS.plotBg,
      font: { family: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif", color: COLORS.text, size: 12 },
      margin: { l: 64, r: 16, t: 22, b: 52 },
      xaxis: { ...axis("Centre-of-mass energy E<sub>cm</sub> (keV)"), range: [log10(xmin), log10(xmax)] },
      yaxis: axis(isS ? `S-factor S(E) (${unit})` : `Cross-section σ(E) (${unit})`),
      showlegend: false,
      hovermode: "closest",
      hoverlabel: { bgcolor: "#111a2e", bordercolor: COLORS.grid, font: { color: COLORS.text, size: 12 } },
      shapes,
      annotations,
    },
    config: {
      responsive: true,
      displaylogo: false,
      // The built-in camera button is replaced by one that exports with a legend (renderChart).
      modeBarButtonsToRemove: ["toImage", "select2d", "lasso2d", "autoScale2d", "toggleSpikelines", "hoverCompareCartesian"],
    },
    export: { format: "png", filename: `fusionml_${plot.reaction_id}_${isS ? "S-factor" : "cross-section"}`, width: 900, height: 600, scale: 2 },
  };
}

/**
 * Figure for PNG export: the chart as shown (current zoom included) plus a legend above the plot
 * and a solid background, so the saved image is readable on its own.
 */
export function exportFigure(data, layout) {
  return {
    data,
    layout: {
      ...layout,
      showlegend: true,
      legend: { orientation: "h", x: 0, y: 1.06, yanchor: "bottom", font: { size: 11, color: COLORS.muted }, bgcolor: "rgba(0,0,0,0)" },
      paper_bgcolor: COLORS.paper,
      margin: { ...layout.margin, t: 90 },
    },
    config: { staticPlot: true },
  };
}

// ------------------------------------------------------------------------------------ rendering

let plotlyPromise = null;

/** Load the vendored Plotly bundle once. */
export function loadPlotly() {
  if (globalThis.Plotly) return Promise.resolve(globalThis.Plotly);
  plotlyPromise ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "vendor/plotly/plotly-basic.min.js";
    script.onload = () => (globalThis.Plotly ? resolve(globalThis.Plotly) : reject(new Error("Plotly did not initialise")));
    script.onerror = () => {
      plotlyPromise = null;
      reject(new Error("The chart library could not be loaded."));
    };
    document.head.append(script);
  });
  return plotlyPromise;
}

/**
 * Draw (or redraw) the figure into `container`. `onPoint(point)` receives measured or ML points
 * that are clicked. Returns false (and clears the chart) if there is nothing to plot.
 */
export async function renderChart(container, plot, { prediction = null, onPoint = null } = {}) {
  const figure = buildFigure(plot, { prediction });
  const Plotly = await loadPlotly();
  if (!figure) {
    Plotly.purge(container);
    container.replaceChildren();
    container.hidden = true;
    return false;
  }
  container.hidden = false; // visible before drawing, so Plotly measures the real width
  container.setAttribute("role", "figure");
  container.setAttribute("aria-label", `${plot.notation}: ${plot.axes.y.label} versus centre-of-mass energy, log–log. The table below lists the same data.`);
  const download = {
    name: "download-png",
    title: "Download PNG (with legend)",
    icon: Plotly.Icons.camera,
    click: (gd) => Plotly.downloadImage(exportFigure(gd.data, gd.layout), figure.export),
  };
  await Plotly.react(container, figure.data, figure.layout, { ...figure.config, modeBarButtonsToAdd: [download] });
  if (onPoint && !container.dataset.clickBound) {
    container.dataset.clickBound = "1";
    container.on("plotly_click", (event) => {
      const pt = event.points?.[0];
      if (!pt) return;
      const group = pt.data.legendgroup;
      if (group === "exp") onPoint({ kind: "measured", x: pt.x, y: pt.y, info: pt.customdata });
      else if (group === "ml") onPoint({ kind: "ml", x: pt.x, y: pt.y });
    });
  }
  return true;
}
