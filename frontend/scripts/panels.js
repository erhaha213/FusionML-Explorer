// Renderers for the information panels. Every value shown comes from an API response and keeps
// its unit and source. Missing data are shown as missing, never filled in.

import { badge, el, errorBox, kv, message, show } from "./dom.js";
import { DASH, fmt, fmtEnergyKeV, fmtEnergyMeV, fmtFactor, fmtPct, fmtQuantityWithUnc, fmtSFactor, fmtSigma, fmtWithUnc, NBSP } from "./format.js";
import { interpolateLogLog } from "./state.js";

const COMPONENT_NAMES = {
  ame2020_mass_table: "masses",
  exfor_tables: "EXFOR",
  endf_deuteron_sublibrary: "ENDF",
  processed_dataset: "dataset",
  trained_model: "model",
  frontend: "frontend",
};

// ------------------------------------------------------------------------------------ header status

export function renderBackendStatus(chip, health, error) {
  if (error) {
    chip.dataset.state = "down";
    chip.textContent = "Backend unreachable";
    chip.title = error.message;
    return;
  }
  const missing = health.missing.map((m) => COMPONENT_NAMES[m] ?? m);
  chip.dataset.state = missing.length ? "partial" : "ok";
  chip.textContent = missing.length ? `Missing: ${missing.join(", ")}` : "Data & model ready";
  chip.title = `FusionML Explorer ${health.version} · Python ${health.python}`;
}

// ------------------------------------------------------------------------------------ reaction display

export function renderReactionDisplay({ analysis, selection, catalog }) {
  const notation = document.getElementById("reaction-notation");
  const equation = document.getElementById("reaction-equation");
  const badges = document.getElementById("reaction-badges");
  notation.textContent = analysis?.notation ?? selection?.notation ?? DASH;
  equation.textContent = analysis?.equation ?? "";
  const items = [];
  if (catalog) items.push(catalog.ml_supported ? badge("ml", "ML model available") : badge("muted", "no ML model", catalog.unsupported_reason));
  else items.push(badge("muted", "custom reaction"));
  const q = analysis?.q_value;
  if (q) items.push(q.exoergic ? badge("ok", "exoergic (Q > 0)") : badge("warn", "endoergic (Q < 0)"));
  if (q?.uses_estimated_masses) items.push(badge("warn", "estimated masses", `AME2020 estimates for ${q.estimated_nuclides.join(", ")}`));
  show(badges, items);
}

// ------------------------------------------------------------------------------------ science panel

function speciesLine(s) {
  return `${s.notation}${s.particle && s.notation !== s.symbol ? ` (${s.symbol})` : ""}`;
}

export function renderScience(container, { analysis, nuclide }) {
  const parts = [];
  if (nuclide) {
    parts.push(el("h3", { class: "subhead", text: "Target nucleus" }));
    parts.push(
      kv([
        ["Element", `${nuclide.element_name} (${nuclide.symbol})`],
        ["Isotope", `${nuclide.notation} · ${nuclide.label}`],
        ["Atomic number Z", String(nuclide.Z)],
        ["Mass number A", String(nuclide.A)],
        ["Composition", `${nuclide.Z} proton${nuclide.Z === 1 ? "" : "s"} + ${nuclide.N} neutron${nuclide.N === 1 ? "" : "s"}`],
        ["Atomic mass", el("span", { class: "num", text: fmtWithUnc(nuclide.atomic_mass_u, nuclide.atomic_mass_uncertainty_u, "u", 10) })],
        ["Mass excess", el("span", { class: "num", text: fmtWithUnc(nuclide.mass_excess_keV, nuclide.mass_excess_uncertainty_keV, "keV", 9) })],
        ["Binding energy / A", nuclide.binding_energy_per_nucleon_MeV == null ? null : el("span", { class: "num", text: `${fmt(nuclide.binding_energy_per_nucleon_MeV, 6)}${NBSP}MeV` })],
        ["Stability", nuclide.unbound_to_emission_of.length ? `unbound: emits ${nuclide.unbound_to_emission_of.join(", ")} spontaneously` : null],
        ["Data quality", nuclide.estimated ? badge("warn", "estimated (AME2020 #)") : badge("ok", "measured (AME2020)")],
      ]),
    );
  }

  if (analysis?.q_value) {
    const q = analysis.q_value;
    parts.push(el("h3", { class: "subhead", text: "Reaction" }));
    parts.push(
      kv([
        ["Notation", analysis.notation],
        ["Equation", analysis.equation],
        ["Products", analysis.products.map(speciesLine).join(" + ")],
        ["Conservation", analysis.conservation.conserved ? "ΔZ = 0, ΔA = 0 ✓" : `ΔZ = ${analysis.conservation.delta_Z}, ΔA = ${analysis.conservation.delta_A}`],
        ["Q-value", el("span", { class: "num", text: fmtWithUnc(q.q_value_MeV, q.q_value_uncertainty_MeV, "MeV", 8) })],
        ["Mass difference", el("span", { class: "num", text: `${fmt(q.mass_difference_u, 7)}${NBSP}u` })],
      ]),
    );

    parts.push(el("h3", { class: "subhead", text: "Energy shared by the products" }));
    const share = analysis.energy_sharing;
    if (share?.available) {
      const rows = share.products.map((p) =>
        el("tr", {}, el("td", { text: p.symbol }), el("td", { class: "num", text: fmtEnergyMeV(p.kinetic_energy_MeV, 5) }), el("td", { class: "num", text: fmtPct(p.fraction, 1) }), el("td", { class: "num muted", text: fmtEnergyMeV(p.nonrelativistic_estimate_MeV, 5) })),
      );
      parts.push(
        el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Product" }), el("th", { class: "num", text: "Kinetic energy" }), el("th", { class: "num", text: "Share" }), el("th", { class: "num", text: "Non-rel." }))), el("tbody", {}, rows))),
        el("p", { class: "hint", text: `Centre-of-mass frame at E_cm = ${fmtEnergyMeV(share.e_cm_MeV)}; exact relativistic two-body kinematics.` }),
      );
    } else {
      parts.push(el("p", { class: "muted small", text: share?.reason ?? "Not available." }));
    }
  } else if (analysis) {
    parts.push(message("info", "Choose a final state", "Pick one of the energetically allowed channels to see the Q-value and the energy split."));
  }

  if (analysis) {
    parts.push(el("h3", { class: "subhead", text: "Entrance channel" }));
    const cb = analysis.coulomb_barrier;
    parts.push(
      kv([
        [
          "Coulomb barrier",
          cb == null ? "not defined (photon)" : cb.no_barrier ? "none (neutral particle)" : el("span", { class: "num", text: `${fmtEnergyMeV(cb.barrier_low_MeV, 3)} – ${fmtEnergyMeV(cb.barrier_high_MeV, 3)}` }),
        ],
        ["Barrier model", cb && !cb.no_barrier ? `touching spheres, r₀ = ${cb.r0_range_fm[0]}–${cb.r0_range_fm[1]} fm (educational estimate)` : null],
        ["Gamow energy E_G", analysis.gamow_energy_keV == null ? null : el("span", { class: "num", text: fmtEnergyKeV(analysis.gamow_energy_keV, 5) })],
        [
          "Lowest breakup",
          analysis.lowest_breakup == null
            ? null
            : analysis.lowest_breakup.threshold_E_cm_MeV === 0
              ? `${analysis.lowest_breakup.notation}: open at all energies (Q = ${fmtEnergyMeV(analysis.lowest_breakup.q_value_MeV)})`
              : `${analysis.lowest_breakup.notation} above E_cm = ${fmtEnergyMeV(analysis.lowest_breakup.threshold_E_cm_MeV, 5)}`,
        ],
      ]),
    );
  }
  parts.push(el("p", { class: "source-line", text: "Masses: AME2020 · Constants: CODATA 2022 · Kinematics: exact relativistic. Calculated properties only; no apparatus guidance." }));
  show(container, parts);
}

// ------------------------------------------------------------------------------------ ML panel

const STATUS_BADGE = {
  ok: ["ok", "inside validated domain"],
  sparse_data: ["warn", "sparse data: less reliable"],
  out_of_domain: ["err", "outside validated domain"],
  unsupported_reaction: ["muted", "no model for this reaction"],
};

export function renderEnergyHint(hintEl, domain) {
  if (!domain) {
    hintEl.textContent = "";
    return;
  }
  const [tmin, tmax] = domain.training_data_range_keV;
  const [wmin, wmax] = domain.training_window_keV;
  hintEl.textContent = `Validated for E_cm ${fmt(tmin, 4)}–${fmt(tmax, 4)} keV (training window ${fmt(wmin, 3)}–${fmt(wmax, 5)} keV). Lab energies refer to the incident deuteron with the target at rest.`;
}

export function renderPrediction(container, result) {
  const [kind, text] = STATUS_BADGE[result.status] ?? ["muted", result.status];
  const parts = [el("div", { class: "badges" }, badge(kind, text))];
  for (const reason of result.reasons ?? []) parts.push(el("p", { class: "small muted", text: reason }));
  const p = result.prediction;
  if (p) {
    parts.push(
      kv([
        ["S-factor", el("span", { class: "ml-value num", text: fmtSFactor(p.S_keVb) })],
        ["Cross-section σ", el("span", { class: "ml-value num", text: fmtSigma(p.sigma_b) })],
        ["E_cm", el("span", { class: "num", text: fmtEnergyKeV(result.E_cm_keV, 5) })],
        ["E_lab", el("span", { class: "num", text: fmtEnergyKeV(result.E_lab_keV, 5) })],
      ]),
    );
    const u = result.uncertainty;
    if (u?.available) {
      const rows = Object.entries(u.intervals).map(([level, v]) =>
        el(
          "tr",
          {},
          el("td", { text: `${Math.round(Number(level) * 100)} %` }),
          el("td", { class: "num", text: `${fmtSFactor(v.S_keVb[0], 3)} – ${fmtSFactor(v.S_keVb[1], 3)}` }),
          el("td", { class: "num", text: `${fmtSigma(v.sigma_b[0], 3)} – ${fmtSigma(v.sigma_b[1], 3)}` }),
          el("td", { class: "num muted", text: `${fmtFactor(v.half_width_dex)} · CV ${fmtPct(v.cv_coverage)}` }),
        ),
      );
      parts.push(
        el("h3", { class: "subhead", text: "Prediction intervals for a new measurement" }),
        el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Level" }), el("th", { class: "num", text: "S" }), el("th", { class: "num", text: "σ" }), el("th", { class: "num", text: "Width · coverage" }))), el("tbody", {}, rows))),
        el("p", { class: "hint", text: "Grouped conformal intervals, validated on experiments not used for training. They include the scatter between experiments; they are not a confidence interval for the true value." }),
      );
    } else if (u) {
      parts.push(el("p", { class: "small muted", text: u.reason }));
    }
  }
  parts.push(el("div", { id: "ml-comparison" }));
  if (result.disclaimer) parts.push(el("p", { class: "hint", text: result.disclaimer }));
  show(container, parts);
}

/** ENDF value and nearby measured points at the predicted energy, in the quantity the graph shows. */
export function renderComparison(container, { result, plot }) {
  if (!container || !result?.prediction || !plot) return;
  const quantity = plot.quantity;
  const predicted = quantity === "S" ? result.prediction.S_keVb : result.prediction.sigma_b;
  const fmtQ = quantity === "S" ? fmtSFactor : fmtSigma;
  const e = result.E_cm_keV;
  const rows = [];
  const endf = plot.layers.endf;
  if (endf?.available) {
    const value = interpolateLogLog(endf.E_cm_keV, endf.values, e);
    rows.push(["ENDF/B-VIII.0 (evaluated)", value == null ? "outside the evaluated range" : `${fmtQ(value)} · ML/ENDF = ${fmt(predicted / value, 3)}`]);
  }
  const exp = plot.layers.experimental;
  if (exp?.available) {
    const near = [];
    for (const s of exp.series) {
      for (const pt of s.points) {
        if (pt.value != null && Math.abs(pt.E_cm_keV - e) <= 0.03 * e) near.push({ s, pt, d: Math.abs(pt.E_cm_keV - e) });
      }
    }
    near.sort((a, b) => a.d - b.d);
    rows.push([
      "Measured within ±3 % in E",
      near.length
        ? el("ul", { class: "plain" }, near.slice(0, 3).map(({ s, pt }) => el("li", { text: `${s.label}: ${fmtQuantityWithUnc(quantity, pt.value, pt.uncertainty)} at ${fmtEnergyKeV(pt.E_cm_keV)}` })))
        : "none in the processed dataset",
    ]);
  }
  show(container, el("h3", { class: "subhead", text: `Reference comparison (${quantity === "S" ? "S-factor" : "cross-section"})` }), kv(rows));
}

export function renderModelCard(container, info, error) {
  if (error) {
    show(container, errorBox(error, "Model information unavailable"));
    return;
  }
  const m = info.cross_validated_metrics;
  const rows = info.supported_reactions.map((r) =>
    el(
      "tr",
      {},
      el("td", { text: r.notation }),
      el("td", { class: "num", text: fmt(m.per_reaction_mae_dex[r.reaction_id], 3) }),
      el("td", { class: "num", text: fmt(m.per_reaction_r2_log10_S[r.reaction_id], 3) }),
      el("td", { class: "num", text: `${fmt(r.training_data_range_keV[0], 3)}–${fmt(r.training_data_range_keV[1], 4)}` }),
      el("td", { text: r.interval_validated ? "yes" : "no" }),
    ),
  );
  show(
    container,
    kv([
      ["Model", `${info.name} v${info.version}`],
      ["Type", info.model_type],
      ["Selected", `${info.candidate}: ${info.candidate_name}`],
      ["Target", info.target],
      ["Training data", `${info.training_data.training_points} points from ${info.training_data.training_experiments} experiments (EXFOR)`],
      ["Accuracy (unseen experiments)", `MAE ${fmt(m.mean_fold_mae_dex, 3)} ± ${fmt(m.se_fold_mae_dex, 2)} dex (typical ${fmtFactor(m.mean_fold_mae_dex)})`],
      ["Trained", info.trained_at_utc],
    ]),
    el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Reaction" }), el("th", { class: "num", text: "MAE (dex)" }), el("th", { class: "num", text: "R²" }), el("th", { class: "num", text: "Data range (keV)" }), el("th", { text: "Intervals" }))), el("tbody", {}, rows))),
    el("h3", { class: "subhead", text: "Limitations" }),
    el("ul", {}, info.limitations.map((l) => el("li", { text: l }))),
    el("p", { class: "hint" }, "Full comparison of all candidate models: ", el("a", { href: "/api/ml/metrics", target: "_blank", rel: "noopener", text: "/api/ml/metrics" }), " and docs/MODEL_EVALUATION.md."),
  );
  for (const w of info.load_warnings ?? []) container.prepend(message("warn", "Model warning", w));
}

// ------------------------------------------------------------------------------------ graph data summary

function range(values) {
  const v = values.filter((x) => x != null);
  return v.length ? [Math.min(...v), Math.max(...v)] : null;
}

export function renderGraphSummary(container, plot) {
  const fmtQ = plot.quantity === "S" ? fmtSFactor : fmtSigma;
  const parts = [el("p", { class: "small muted", text: `${plot.notation} · ${plot.axes.y.label} [${plot.axes.y.unit}] versus ${plot.axes.x.label} [${plot.axes.x.unit}], log–log.` })];
  const { experimental: exp, endf, ml } = plot.layers;

  if (ml) {
    if (ml.available) {
      const r = range(ml.E_cm_keV);
      parts.push(kv([["ML prediction", `${ml.label}; ${fmtEnergyKeV(r[0])} – ${fmtEnergyKeV(r[1])}; ${Object.keys(ml.bands).length ? `bands at ${Object.keys(ml.bands).map((l) => `${Math.round(l * 100)} %`).join(" and ")}` : ml.bands_note}`]]));
    } else parts.push(message("info", "ML layer not shown", ml.reason));
  }
  if (endf) {
    if (endf.available) {
      const r = range(endf.E_cm_keV);
      const peak = Math.max(...endf.values.filter((x) => x != null));
      parts.push(kv([["Evaluated curve", `ENDF/B-VIII.0 MAT ${endf.mat} MT ${endf.mt}; ${fmtEnergyKeV(r[0])} – ${fmtEnergyKeV(r[1])}; maximum ${fmtQ(peak)}`]]));
    } else parts.push(message("info", "Evaluated curve not shown", endf.reason));
  }
  if (exp) {
    if (exp.available) {
      const rows = exp.series.map((s) => {
        const inside = s.points.filter((p) => p.in_training_window).length;
        return el(
          "tr",
          {},
          el("td", {}, el("a", { href: s.exfor_url, target: "_blank", rel: "noopener", text: s.label })),
          el("td", { text: s.reported_quantity === "SFC" ? "S-factor" : "σ" }),
          el("td", { class: "num", text: String(s.points.length) }),
          el("td", { class: "num", text: String(inside) }),
          el("td", { class: "num", text: s.exfor_entry_id }),
        );
      });
      parts.push(
        el("h3", { class: "subhead", text: `Measured data: ${exp.n_points} points from ${exp.n_experiments} experiments (EXFOR)` }),
        el("div", { class: "table-wrap", style: { maxHeight: "260px" } }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Experiment" }), el("th", { text: "Reported as" }), el("th", { class: "num", text: "Points" }), el("th", { class: "num", text: "In window" }), el("th", { class: "num", text: "EXFOR" }))), el("tbody", {}, rows))),
      );
    } else parts.push(message("info", "No measured data", exp.reason));
  }
  if (plot.training_window_keV) parts.push(el("p", { class: "hint", text: `ML training window: ${fmt(plot.training_window_keV[0], 3)}–${fmt(plot.training_window_keV[1], 5)} keV (E_cm).` }));
  parts.push(el("p", { class: "source-line", text: plot.provenance }));
  show(container, parts);
}

// ------------------------------------------------------------------------------------ visualization summary and preview

export function renderVizSummary(container, scene, animationState) {
  const t = scene.target;
  const b = scene.beam;
  const dot = (c) => el("span", { class: "color-dot", style: { background: c } });
  show(
    container,
    el("div", { class: "card" }, el("span", { class: "eyebrow", text: "Target (drawn)" }), dot(t.color), `${t.notation}: ${t.nucleons.protons} p + ${t.nucleons.neutrons} n`),
    el("div", { class: "card" }, el("span", { class: "eyebrow", text: "Incident particle (conceptual)" }), dot(b.color), `${b.particle.symbol} (${b.particle.name}) · ${b.enabled ? "beam shown" : "beam hidden"}`),
    el("div", { class: "card" }, el("span", { class: "eyebrow", text: "Scene" }), `${scene.display_mode.toUpperCase()} · brightness ${fmt(scene.brightness, 2)}× · ${animationState}`),
  );
}

const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

/** Nucleons on a sunflower (phyllotaxis) disc: an illustrative packing, not nuclear structure. */
function nucleonCluster(cx, cy, radius, protons, neutrons, colors, maxDrawn = 80) {
  const g = svg("g");
  const total = protons + neutrons;
  const drawn = Math.min(total, maxDrawn);
  const drawnProtons = Math.round((protons / Math.max(total, 1)) * drawn);
  const r = drawn === 1 ? radius * 0.55 : radius / Math.sqrt(drawn) * 0.95;
  const golden = Math.PI * (3 - Math.sqrt(5));
  const order = Array.from({ length: drawn }, (_, i) => i);
  // Interleave protons and neutrons so that neither type collects on one side.
  const isProton = order.map((i) => Math.floor(((i + 1) * drawnProtons) / drawn) > Math.floor((i * drawnProtons) / drawn));
  order.forEach((i) => {
    const rr = drawn === 1 ? 0 : radius * 0.82 * Math.sqrt((i + 0.5) / drawn);
    const a = i * golden;
    g.append(svg("circle", { cx: cx + rr * Math.cos(a), cy: cy + rr * Math.sin(a), r, fill: isProton[i] ? colors.proton : colors.neutron, stroke: "rgba(0,0,0,.35)", "stroke-width": 0.6 }));
  });
  return { g, truncated: total > maxDrawn };
}

export function renderScenePreview(stage, scene) {
  const W = 640;
  const H = 360;
  const t = scene.target;
  const b = scene.beam;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Illustrative drawing of a ${b.particle.name} approaching ${t.notation}`, width: "100%", height: "100%" });
  root.style.filter = `brightness(${scene.brightness})`;
  const cx = W / 2;
  const cy = H / 2;
  const R = Math.min(140, 26 * t.visual_radius * Math.cbrt(Math.max(t.A, 1)));
  const defs = svg("defs");
  const glow = svg("radialGradient", { id: "target-glow" });
  glow.append(svg("stop", { offset: "0%", "stop-color": t.color, "stop-opacity": 0.55 }), svg("stop", { offset: "100%", "stop-color": t.color, "stop-opacity": 0 }));
  const blur = svg("filter", { id: "beam-blur", x: "-20%", y: "-200%", width: "140%", height: "500%" });
  blur.append(svg("feGaussianBlur", { stdDeviation: 4 }));
  defs.append(glow, blur);
  root.append(defs, svg("circle", { cx, cy, r: R * 1.7, fill: "url(#target-glow)" }));

  if (b.enabled) {
    const dir = { right: [-1, 0], left: [1, 0], down: [0, -1], up: [0, 1] }[b.direction] ?? [-1, 0];
    const start = [cx + dir[0] * (W / 2), cy + dir[1] * (H / 2)];
    const end = [cx + dir[0] * R * 1.25, cy + dir[1] * R * 1.25];
    const line = { x1: start[0], y1: start[1], x2: end[0], y2: end[1], "stroke-linecap": "round" };
    root.append(
      svg("line", { ...line, stroke: b.color, "stroke-width": b.width * 4, "stroke-opacity": b.visual_intensity * 0.6, filter: "url(#beam-blur)" }),
      svg("line", { ...line, stroke: b.color, "stroke-width": Math.max(1, b.width), "stroke-opacity": 0.35 + 0.65 * b.visual_intensity }),
    );
    if (b.particle.A > 0) {
      const p = nucleonCluster(end[0] + dir[0] * 34, end[1] + dir[1] * 34, 9 + 4 * Math.cbrt(b.particle.A), b.particle.Z, b.particle.A - b.particle.Z, { proton: t.nucleons.proton_color, neutron: t.nucleons.neutron_color });
      root.append(p.g);
    } else {
      root.append(svg("circle", { cx: end[0] + dir[0] * 34, cy: end[1] + dir[1] * 34, r: 6, fill: b.color }));
    }
  }

  const cluster = nucleonCluster(cx, cy, R, t.nucleons.protons, t.nucleons.neutrons, { proton: t.nucleons.proton_color, neutron: t.nucleons.neutron_color });
  root.append(cluster.g);
  if (scene.show_labels) {
    const label = (x, y, text, size = 18) => {
      const n = svg("text", { x, y, fill: "#e6edf7", "font-size": size, "font-family": "system-ui, sans-serif", "text-anchor": "middle" });
      n.textContent = text;
      return n;
    };
    root.append(label(cx, Math.min(H - 12, cy + R + 30), `${t.notation}  (${t.nucleons.protons}p + ${t.nucleons.neutrons}n)`));
    if (b.enabled) root.append(label(48, 28, `incident: ${b.particle.symbol}`, 15));
    if (cluster.truncated) root.append(label(cx, 22, `showing 80 of ${t.A} nucleons`, 13));
  }
  show(stage, root);
}

// ------------------------------------------------------------------------------------ sources

export function renderSources(container, sources, available, error) {
  if (error) {
    show(container, errorBox(error, "Source information unavailable"));
    return;
  }
  const rows = sources.sources.map((s) => {
    const integrity = s.sha256 ? `SHA-256 ${s.sha256.slice(0, 12)}…` : s.details?.commit ? `commit ${s.details.commit.slice(0, 8)} · ${s.details.file_count} files` : DASH;
    return el(
      "tr",
      {},
      el("td", { text: s.title }),
      el("td", { text: s.version }),
      el("td", { text: s.data_type }),
      el("td", { class: "num", text: integrity }),
      el("td", { text: s.license }),
      el("td", { class: "num", text: s.retrieved_at_utc?.slice(0, 10) ?? DASH }),
    );
  });
  const parts = [
    el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, ["Source", "Version", "Type", "Integrity", "Licence", "Retrieved"].map((h) => el("th", { text: h })))), el("tbody", {}, rows))),
  ];
  if (available) {
    const t = available.totals;
    parts.push(el("p", { class: "small muted", text: `Processed dataset: ${t.training_points} training points from ${t.training_entries} experiments (${t.tables_included} of ${t.tables} EXFOR tables passed quality control).` }));
  }
  parts.push(el("p", { class: "hint", text: `${sources.note} Full bibliography with verification notes: docs/REFERENCES.md.` }));
  show(container, parts);
}
