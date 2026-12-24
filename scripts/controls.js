// Reaction selection (curated presets or a custom target + particle + channel) and the
// visual-parameter form. All choices come from the backend catalogs; nothing is hard-coded.

import { api } from "./api.js";
import { badge, el, errorBox, loading, message, show } from "./dom.js";
import { fmtEnergyMeV } from "./format.js";
import { createRequestTracker, getPath } from "./state.js";

const tracker = createRequestTracker();

// ------------------------------------------------------------------------------------ tabs

function initTabs(tabs, onActivate) {
  const activate = (tab, focus = false) => {
    for (const t of tabs) {
      const selected = t === tab;
      t.setAttribute("aria-selected", String(selected));
      t.tabIndex = selected ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !selected;
    }
    if (focus) tab.focus();
    onActivate?.(tab.id);
  };
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      activate(tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length], true);
    });
  });
  return activate;
}

// ------------------------------------------------------------------------------------ presets

function renderPresets(container, reactions, onPick) {
  const buttons = reactions.map((r) =>
    el(
      "button",
      {
        type: "button",
        class: "preset",
        role: "radio",
        "aria-checked": "false",
        "aria-label": `${r.short_label}: ${r.notation}${r.ml_supported ? ", ML model available" : ", physics only"}`,
        tabindex: "-1",
        dataset: { id: r.id },
      },
      el("span", { class: "preset__label", text: r.short_label }),
      el("span", { class: "preset__notation", text: r.notation }),
      r.ml_supported ? badge("ml", "ML", "A trained model is available for this reaction") : badge("muted", "physics", r.unsupported_reason ?? "No ML model"),
    ),
  );
  show(container, buttons);
  container.removeAttribute("aria-busy");
  const pick = (button, focus = false) => {
    for (const b of buttons) {
      const on = b === button;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
    }
    if (focus) button.focus();
    onPick(reactions.find((r) => r.id === button.dataset.id));
  };
  buttons.forEach((button, i) => {
    button.addEventListener("click", () => pick(button));
    button.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      pick(buttons[(i + step + buttons.length) % buttons.length], true);
    });
  });
  return (id) => {
    const button = buttons.find((b) => b.dataset.id === id);
    if (button) pick(button);
  };
}

// ------------------------------------------------------------------------------------ custom builder

function option(value, text, selected = false) {
  const o = el("option", { value, text });
  o.selected = selected;
  return o;
}

function initCustomBuilder({ elements, particles, reactions, onPick }) {
  const selElement = document.getElementById("sel-element");
  const selIsotope = document.getElementById("sel-isotope");
  const selParticle = document.getElementById("sel-particle");
  const channelBox = document.getElementById("channel-list");
  const catalogTargets = new Set(reactions.map((r) => r.target));

  show(selElement, elements.filter((e) => e.Z > 0).map((e) => option(String(e.Z), `${e.symbol}: ${e.name} (Z = ${e.Z})`, e.Z === 1)));
  show(selParticle, particles.map((p) => option(p.code, `${p.symbol}: ${p.name}`, p.code === "d")));

  async function loadIsotopes() {
    const token = tracker.begin("isotopes");
    selIsotope.disabled = true;
    show(selIsotope, option("", "Loading…"));
    try {
      const list = await api.nuclides(Number(selElement.value));
      if (!tracker.isCurrent("isotopes", token)) return;
      const preferred = list.find((n) => catalogTargets.has(n.label)) ?? list.find((n) => !n.estimated) ?? list[0];
      show(selIsotope, list.map((n) => option(n.label, `${n.notation}  (${n.label}, N = ${n.N})${n.estimated ? " · est." : ""}`, n === preferred)));
      selIsotope.disabled = false;
      await loadChannels();
    } catch (err) {
      if (tracker.isCurrent("isotopes", token)) show(channelBox, errorBox(err, "Could not load isotopes"));
    }
  }

  async function loadChannels() {
    const target = selIsotope.value;
    const projectile = selParticle.value;
    if (!target) return;
    const token = tracker.begin("channels");
    show(channelBox, loading("Finding energetically allowed channels…"));
    try {
      const analysis = await api.analyseReaction({ target, projectile });
      if (!tracker.isCurrent("channels", token)) return;
      const channels = analysis.two_body_channels;
      if (!channels.length) {
        show(channelBox, message("info", "No two-body channel", "No two-body final state with AME2020 masses exists for this pair."));
        return;
      }
      const radios = channels.map((c, i) => {
        const id = `channel-${i}`;
        const input = el("input", { type: "radio", name: "channel", id, value: String(i) });
        const detail = c.exoergic ? `Q = ${fmtEnergyMeV(c.q_value_MeV)}` : `Q = ${fmtEnergyMeV(c.q_value_MeV)}, threshold ${fmtEnergyMeV(c.threshold_E_cm_MeV)} (CM)`;
        const unbound = Object.keys(c.unbound_products).length ? " · unbound product" : "";
        input.addEventListener("change", () => onPick({ kind: "custom", target, projectile, products: c.products, notation: c.notation }));
        return el("label", { class: "channel", for: id }, input, el("span", { text: c.notation }), el("span", { class: "muted", text: detail + unbound }));
      });
      show(channelBox, radios);
      const first = radios.find((_, i) => channels[i].exoergic) ?? radios[0];
      const input = first.querySelector("input");
      input.checked = true;
      input.dispatchEvent(new Event("change"));
    } catch (err) {
      if (tracker.isCurrent("channels", token)) show(channelBox, errorBox(err, "Could not analyse this pair"));
    }
  }

  selElement.addEventListener("change", loadIsotopes);
  selIsotope.addEventListener("change", loadChannels);
  selParticle.addEventListener("change", loadChannels);
  return { start: loadIsotopes, refresh: loadChannels };
}

// ------------------------------------------------------------------------------------ public

export function initReactionSelector({ reactions, particles, elements, onSelect }) {
  const pickPreset = renderPresets(document.getElementById("preset-list"), reactions, (r) =>
    onSelect({ kind: "preset", reactionId: r.id, target: r.target, projectile: r.projectile, products: r.products, notation: r.notation }),
  );
  const builder = initCustomBuilder({ elements, particles, reactions, onPick: onSelect });
  let builderStarted = false;
  let lastPreset = null;
  initTabs([document.getElementById("tab-presets"), document.getElementById("tab-custom")], (tabId) => {
    if (tabId === "tab-custom") {
      if (!builderStarted) {
        builderStarted = true;
        builder.start();
      } else {
        builder.refresh();
      }
    } else if (lastPreset) {
      pickPreset(lastPreset);
    }
  });
  return {
    selectPreset(id) {
      lastPreset = id;
      pickPreset(id);
    },
    rememberPreset(id) {
      lastPreset = id;
    },
  };
}

// ------------------------------------------------------------------------------------ visual parameters

const OUTPUT_FORMAT = {
  "target.visual_radius": (v) => v.toFixed(1),
  "beam.width": (v) => v.toFixed(1),
  "beam.animation_speed": (v) => `${v.toFixed(1)}×`,
  "beam.visual_intensity": (v) => v.toFixed(2),
  brightness: (v) => `${v.toFixed(1)}×`,
};

function readInput(input) {
  if (input.type === "checkbox") return input.checked;
  if (input.type === "range") return Number(input.value);
  return input.value;
}

export function initVisualControls(form, onChange) {
  const inputs = [...form.querySelectorAll("input[name]")];
  const updateOutput = (input) => {
    const fmtOut = OUTPUT_FORMAT[input.name];
    const out = input.id && form.querySelector(`output[for="${input.id}"]`);
    if (fmtOut && out) out.textContent = fmtOut(Number(input.value));
  };
  for (const input of inputs) {
    const event = input.type === "range" || input.type === "color" ? "input" : "change";
    input.addEventListener(event, () => {
      if (input.type === "radio" && !input.checked) return;
      updateOutput(input);
      onChange(input.name, readInput(input));
    });
  }
  return {
    /** Show a configuration in the form. `fallbackColor` is used when the config has no target colour. */
    apply(config, fallbackColor) {
      for (const input of inputs) {
        let value = getPath(config, input.name);
        if (input.name === "target.color" && !value) value = fallbackColor;
        if (value === undefined || value === null) continue;
        if (input.type === "checkbox") input.checked = Boolean(value);
        else if (input.type === "radio") input.checked = input.value === value;
        else input.value = String(value).toLowerCase();
        updateOutput(input);
      }
    },
  };
}
