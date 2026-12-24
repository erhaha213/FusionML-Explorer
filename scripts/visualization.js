// Illustrative 3D/2D animation of a conceptual incident particle reaching a target nucleus.
//
// Scene settings come from the backend (/api/config → scene). Reaction products come from the
// physics analysis of the selected reaction. Nothing here is quantitative: sizes, speeds, colours
// and timing are visual choices, and the panel says so.

import * as THREE from "three";

import { createBeam } from "./beam.js";
import { createNucleus, createPhoton } from "./nucleus.js";
import { cycleAngle, easeInOut, productMotion, timeline } from "./scene-math.js";

const PHOTON_COLOR = "#ffe066";
const PRODUCT_TINT = "#cbd5e1";

export function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

const prefersReducedMotion = () => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

export class FusionScene {
  constructor(stage) {
    this.stage = stage;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    this.renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio ?? 1, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;

    const canvas = this.renderer.domElement;
    canvas.className = "viz-canvas";
    canvas.setAttribute("role", "img");
    canvas.tabIndex = 0;
    this.labelLayer = Object.assign(document.createElement("div"), { className: "viz-labels" });
    this.labelLayer.setAttribute("aria-hidden", "true");
    const legend = Object.assign(document.createElement("div"), { className: "viz-legend" });
    legend.setAttribute("aria-hidden", "true");
    this.legend = legend;
    const tag = Object.assign(document.createElement("div"), { className: "viz-tag", textContent: "not to scale" });
    tag.setAttribute("aria-hidden", "true");
    stage.replaceChildren(canvas, this.labelLayer, legend, tag);
    stage.classList.add("viz-stage--webgl");

    this.scene = new THREE.Scene();
    this.world = new THREE.Group();
    this.scene.add(this.world);
    this.scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(4, 6, 8);
    const rim = new THREE.DirectionalLight(0x7dd3fc, 0.7);
    rim.position.set(-6, -3, -4);
    this.scene.add(key, rim);

    this.perspective = new THREE.PerspectiveCamera(38, 16 / 9, 0.1, 500);
    this.orthographic = new THREE.OrthographicCamera(-8, 8, 4.5, -4.5, 0.1, 500);

    this.flash = new THREE.Mesh(
      new THREE.SphereGeometry(1, 32, 16),
      new THREE.MeshBasicMaterial({ color: 0xfff4d6, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    this.world.add(this.flash);

    this.config = null;
    this.productSpecs = [];
    this.productObjects = [];
    this.productCycle = -1;
    this.target = null;
    this.beam = null;
    this.buildKey = "";
    this.state = "stopped";
    this.time = 0;
    this.yaw = -0.35;
    this.pitch = 0.18;
    this.extent = 6;
    this.visible = true;
    this.dirty = true;
    this.frames = 0;
    this.labels = new Map();
    this.reducedMotion = prefersReducedMotion();

    stage.dataset.state = this.state;
    this.#bindEvents(canvas);
    this.last = performance.now();
    this.loop = this.loop.bind(this);
    requestAnimationFrame(this.loop);
    stage.fusionScene = this; // handle for debugging and browser tests
  }

  // --------------------------------------------------------------------------------- public API

  /** Apply a scene description from the backend (POST /api/visualization/config or PUT /api/config). */
  apply(scene) {
    this.config = scene;
    const t = scene.target;
    const b = scene.beam;
    const key = JSON.stringify([t.Z, t.A, t.visual_radius, t.nucleons.proton_color, t.nucleons.neutron_color, b.particle.code, b.direction, b.enabled, scene.display_mode]);
    if (key !== this.buildKey) {
      this.buildKey = key;
      this.#rebuild();
    }
    this.target.setTint(t.color);
    this.beam?.setStyle({ color: b.color, width: b.width, intensity: b.visual_intensity });
    this.renderer.toneMappingExposure = scene.brightness;
    this.labelLayer.hidden = !scene.show_labels;
    this.legend.hidden = !scene.show_labels;
    this.#renderLegend();
    this.renderer.domElement.setAttribute(
      "aria-label",
      `Illustrative ${scene.display_mode.toUpperCase()} animation: ${b.enabled ? `${b.particle.name} approaching ` : ""}${t.notation} (${t.nucleons.protons} protons, ${t.nucleons.neutrons} neutrons). Not to scale.`,
    );
    this.setState(scene.animation_state);
    this.dirty = true;
  }

  /** Products of the selected reaction: [{Z, A, notation, symbol}] (empty = no final state chosen). */
  setProducts(products) {
    this.productSpecs = (products ?? []).map((p) => ({ Z: p.Z, A: p.A, notation: p.notation, symbol: p.symbol }));
    this.#clearProducts();
    this.dirty = true;
  }

  setState(state) {
    if (!["playing", "paused", "stopped"].includes(state) || state === this.state) return;
    this.state = state;
    if (state === "stopped") this.time = 0;
    this.stage.dataset.state = state;
    this.dirty = true;
  }

  dispose() {
    this.disposed = true;
    this.resizeObserver?.disconnect();
    this.intersectionObserver?.disconnect();
    this.#clearProducts();
    this.target?.dispose();
    this.beam?.dispose();
    this.renderer.dispose();
  }

  // --------------------------------------------------------------------------------- building

  #rebuild() {
    const scene = this.config;
    const t = scene.target;
    const b = scene.beam;
    this.target?.dispose();
    this.target && this.world.remove(this.target.group);
    this.beam?.dispose();
    this.beam && this.world.remove(this.beam.group);
    this.#clearProducts();

    const colors = { protonColor: t.nucleons.proton_color, neutronColor: t.nucleons.neutron_color };
    this.target = createNucleus({ protons: t.nucleons.protons, neutrons: t.nucleons.neutrons, visualScale: t.visual_radius, tint: t.color, ...colors });
    this.world.add(this.target.group);
    this.extent = Math.max(6, this.target.radius * 3.2);
    this.beam = b.enabled
      ? createBeam({ direction: b.direction, color: b.color, width: b.width, intensity: b.visual_intensity, particle: b.particle, targetRadius: this.target.radius, length: this.extent * 1.15, ...colors })
      : null;
    if (this.beam) this.world.add(this.beam.group);
    this.#frameCamera();
  }

  #clearProducts() {
    for (const p of this.productObjects) {
      this.world.remove(p.object.group);
      p.object.dispose();
    }
    this.productObjects = [];
    this.productCycle = -1;
  }

  #buildProducts(cycle) {
    this.#clearProducts();
    this.productCycle = cycle;
    if (!this.productSpecs.length) return;
    // Qualitative momentum balance (scene-math.productMotion, unit-tested): two massive products
    // move back to back with speeds ∝ 1/m, and a photon is fastest.
    const motion = productMotion(this.productSpecs, cycleAngle(cycle));
    const colors = { protonColor: this.config.target.nucleons.proton_color, neutronColor: this.config.target.nucleons.neutron_color };
    this.productSpecs.forEach((spec, i) => {
      const dir = new THREE.Vector3(...motion[i].dir);
      const object =
        spec.A > 0
          ? createNucleus({ protons: spec.Z, neutrons: spec.A - spec.Z, visualScale: 0.8, tint: PRODUCT_TINT, ...colors })
          : createPhoton(PHOTON_COLOR, dir);
      this.world.add(object.group);
      this.productObjects.push({ spec, object, dir, speed: motion[i].speed });
    });
  }

  #frameCamera() {
    const w = Math.max(this.stage.clientWidth, 1);
    const h = Math.max(this.stage.clientHeight, 1);
    const aspect = w / h;
    const halfHeight = this.extent * 0.62;
    this.perspective.aspect = aspect;
    this.perspective.position.set(0, 0, halfHeight / Math.tan(THREE.MathUtils.degToRad(this.perspective.fov / 2)));
    this.perspective.lookAt(0, 0, 0);
    this.perspective.updateProjectionMatrix();
    Object.assign(this.orthographic, { left: -halfHeight * aspect, right: halfHeight * aspect, top: halfHeight, bottom: -halfHeight });
    this.orthographic.position.set(0, 0, 50);
    this.orthographic.lookAt(0, 0, 0);
    this.orthographic.updateProjectionMatrix();
    this.dirty = true;
  }

  // --------------------------------------------------------------------------------- frame update

  #update(dt) {
    if (!this.config || !this.target) return;
    const speed = this.config.beam.animation_speed;
    if (this.state === "playing") this.time += dt * speed;
    const is3d = this.config.display_mode === "3d";
    this.world.rotation.set(is3d ? this.pitch : 0, is3d ? this.yaw : 0, 0);
    if (is3d && this.state === "playing" && !this.reducedMotion) this.target.group.rotation.y += dt * 0.25 * speed;
    if (!is3d) this.target.group.rotation.set(0, 0, 0);

    const animating = this.beam && this.state !== "stopped";
    const tl = animating ? timeline(this.time) : { phase: "idle", progress: 0, cycle: 0 };
    this.stage.dataset.phase = tl.phase;
    this.flash.material.opacity = 0;
    let targetAlpha = 1;
    let projectileProgress = this.beam ? 0 : null;

    if (tl.phase === "approach") {
      projectileProgress = tl.progress;
    } else if (tl.phase === "flash") {
      projectileProgress = null;
      this.flash.scale.setScalar(this.target.radius * (0.7 + 2.3 * tl.progress));
      this.flash.material.opacity = 0.85 * (1 - tl.progress);
      targetAlpha = this.productSpecs.length ? 1 - tl.progress : 1;
      if (this.productCycle !== tl.cycle) this.#buildProducts(tl.cycle);
    } else if (tl.phase === "products") {
      projectileProgress = null;
      targetAlpha = this.productSpecs.length ? 0 : 1;
      if (this.productCycle !== tl.cycle) this.#buildProducts(tl.cycle);
    } else if (tl.phase === "rest") {
      projectileProgress = null;
      targetAlpha = this.productSpecs.length ? tl.progress : 1;
    }

    this.target.setOpacity(targetAlpha);
    this.beam?.update(animating ? this.time : 0, projectileProgress);

    const showProducts = tl.phase === "flash" || tl.phase === "products";
    const travel = tl.phase === "products" ? easeInOut(tl.progress) : 0;
    const fade = tl.phase === "products" && tl.progress > 0.7 ? 1 - (tl.progress - 0.7) / 0.3 : 1;
    for (const p of this.productObjects) {
      p.object.group.position.copy(p.dir).multiplyScalar(this.extent * 0.95 * p.speed * travel);
      p.object.group.rotation.z += dt * 0.8;
      p.object.setOpacity(showProducts ? fade : 0);
    }
    this.#updateLabels(tl, projectileProgress);
  }

  #label(key, text) {
    let node = this.labels.get(key);
    if (!node) {
      node = Object.assign(document.createElement("span"), { className: "viz-label" });
      this.labelLayer.append(node);
      this.labels.set(key, node);
    }
    if (node.textContent !== text) node.textContent = text;
    return node;
  }

  #place(node, object3d, offsetY) {
    const camera = this.#camera();
    const v = new THREE.Vector3();
    object3d.getWorldPosition(v);
    v.y += offsetY;
    v.project(camera);
    const w = this.stage.clientWidth;
    const h = this.stage.clientHeight;
    node.style.transform = `translate(${((v.x + 1) / 2) * w}px, ${((1 - v.y) / 2) * h}px) translate(-50%, -100%)`;
    node.hidden = v.z > 1;
  }

  #updateLabels(tl, projectileProgress) {
    if (!this.config.show_labels) return;
    const t = this.config.target;
    const seen = new Set();
    const show = (key, text, object3d, offset) => {
      seen.add(key);
      this.#place(this.#label(key, text), object3d, offset);
    };
    if (tl.phase !== "products") show("target", `${t.notation} (${t.nucleons.protons}p + ${t.nucleons.neutrons}n)`, this.target.group, this.target.radius * 1.25);
    if (this.beam && projectileProgress !== null) show("projectile", this.config.beam.particle.symbol, this.beam.projectile.group, this.beam.projectile.radius * 1.6 + 0.2);
    if (tl.phase === "products") this.productObjects.forEach((p, i) => show(`product-${i}`, p.spec.notation, p.object.group, p.object.radius * 1.4 + 0.2));
    for (const [key, node] of this.labels) if (!seen.has(key)) node.hidden = true;
  }

  #renderLegend() {
    const n = this.config.target.nucleons;
    this.legend.replaceChildren(
      ...[
        [n.proton_color, "proton"],
        [n.neutron_color, "neutron"],
      ].map(([color, text]) => {
        const item = document.createElement("span");
        const dot = document.createElement("i");
        dot.style.background = color;
        item.append(dot, text);
        return item;
      }),
    );
  }

  #camera() {
    return this.config?.display_mode === "2d" ? this.orthographic : this.perspective;
  }

  loop(now) {
    if (this.disposed) return;
    // Clamp long gaps (tab switches, slow frames) so the animation never jumps by more than 0.25 s.
    const dt = Math.min((now - this.last) / 1000, 0.25);
    this.last = now;
    const active = this.state === "playing" || this.dragging;
    if (this.visible && !document.hidden && (active || this.dirty)) {
      this.#update(this.state === "playing" ? dt : 0);
      this.renderer.render(this.scene, this.#camera());
      this.frames += 1;
      this.dirty = false;
    }
    requestAnimationFrame(this.loop);
  }

  // --------------------------------------------------------------------------------- events

  #bindEvents(canvas) {
    this.resizeObserver = new ResizeObserver(() => {
      this.renderer.setSize(Math.max(this.stage.clientWidth, 1), Math.max(this.stage.clientHeight, 1), false);
      this.#frameCamera();
    });
    this.resizeObserver.observe(this.stage);
    this.intersectionObserver = new IntersectionObserver(([entry]) => {
      this.visible = entry.isIntersecting;
      this.dirty = true;
    });
    this.intersectionObserver.observe(this.stage);
    document.addEventListener("visibilitychange", () => (this.dirty = true));
    globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").addEventListener?.("change", (e) => (this.reducedMotion = e.matches));

    // Drag (or arrow keys) to rotate the 3D view.
    let lastX = 0;
    let lastY = 0;
    canvas.addEventListener("pointerdown", (e) => {
      if (this.config?.display_mode !== "3d") return;
      this.dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!this.dragging) return;
      this.yaw += (e.clientX - lastX) * 0.01;
      this.pitch = THREE.MathUtils.clamp(this.pitch + (e.clientY - lastY) * 0.01, -1.3, 1.3);
      lastX = e.clientX;
      lastY = e.clientY;
      this.dirty = true;
    });
    const end = () => {
      this.dragging = false;
      this.dirty = true;
    };
    canvas.addEventListener("pointerup", end);
    canvas.addEventListener("pointercancel", end);
    canvas.addEventListener("keydown", (e) => {
      if (this.config?.display_mode !== "3d") return;
      const step = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.12], ArrowDown: [0, 0.12] }[e.key];
      if (!step) return;
      e.preventDefault();
      this.yaw += step[0];
      this.pitch = THREE.MathUtils.clamp(this.pitch + step[1], -1.3, 1.3);
      this.dirty = true;
    });
    canvas.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      this.stage.dispatchEvent(new CustomEvent("fusionml:webgl-lost", { bubbles: true }));
    });
  }
}
