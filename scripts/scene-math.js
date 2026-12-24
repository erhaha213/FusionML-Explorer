// Pure geometry and timing for the illustrative animation (no three.js, no DOM; unit-tested).
//
// Nothing here is a physical simulation. Positions are a pleasing packing of the correct number of
// protons and neutrons. Product motion follows momentum balance only qualitatively, so that the
// lighter product moves faster, as it does in reality.

const GOLDEN = Math.PI * (3 - Math.sqrt(5));

/** Radical inverse in base b: the Halton low-discrepancy sequence. */
function halton(index, base) {
  let f = 1;
  let r = 0;
  let i = index;
  while (i > 0) {
    f /= base;
    r += f * (i % base);
    i = Math.floor(i / base);
  }
  return r;
}

/** Spread `protons` among `n` slots as evenly as possible (Bresenham), so neither type clusters on one side. */
export function interleave(n, protons) {
  return Array.from({ length: n }, (_, i) => Math.floor(((i + 1) * protons) / n) > Math.floor((i * protons) / n));
}

const SMALL = {
  1: [[0, 0, 0]],
  2: [[-0.5, 0, 0], [0.5, 0, 0]],
  3: [[0, 0.55, 0], [-0.48, -0.28, 0], [0.48, -0.28, 0]],
  4: [[0, 0.6, 0], [0.57, -0.2, 0], [-0.28, -0.2, 0.49], [-0.28, -0.2, -0.49]],
};

/**
 * Nucleon centres inside a unit ball, a proton/neutron flag for each, and the nucleon radius,
 * all in units of the nucleus radius. Large nuclei are capped at `maxDrawn` spheres.
 */
export function nucleonLayout(protons, neutrons, { maxDrawn = 300 } = {}) {
  const total = protons + neutrons;
  if (!Number.isInteger(protons) || !Number.isInteger(neutrons) || protons < 0 || neutrons < 0 || total < 1) {
    throw new RangeError("A nucleus needs at least one nucleon and non-negative integer counts");
  }
  const n = Math.min(total, maxDrawn);
  const drawnProtons = Math.round((protons / total) * n);
  let positions;
  let radius;
  if (SMALL[n]) {
    positions = SMALL[n].map((p) => [...p]);
    radius = n === 1 ? 0.62 : 0.46;
  } else {
    radius = 0.8 / Math.cbrt(n);
    const extent = 1 - radius * 0.6;
    positions = Array.from({ length: n }, (_, k) => {
      const i = k + 1;
      const r = extent * Math.cbrt(halton(i, 2));
      const cosT = 1 - 2 * halton(i, 3);
      const sinT = Math.sqrt(Math.max(0, 1 - cosT * cosT));
      const phi = 2 * Math.PI * halton(i, 5);
      return [r * sinT * Math.cos(phi), r * cosT, r * sinT * Math.sin(phi)];
    });
  }
  return { positions, isProton: interleave(n, drawnProtons), nucleonRadius: radius, drawn: n, truncated: total > maxDrawn };
}

/** Drawing radius of a nucleus of mass number A (∝ A^⅓, scaled by the user's size control). */
export function nucleusRadius(A, visualScale = 1) {
  return 0.55 * visualScale * Math.cbrt(Math.max(A, 1));
}

/**
 * Qualitative product motion: unit directions in the drawing plane and relative speeds (fastest = 1).
 * Two massive bodies: back to back, with speeds in the ratio m₂ : m₁ (momentum balance).
 * A photon gets speed 1 and its partner a small recoil. More than two bodies: evenly spread
 * directions, speeds ∝ 1/A.
 */
export function productMotion(products, angle = 0) {
  const n = products.length;
  if (n === 0) return [];
  const mass = (p) => (p.A > 0 ? p.A : 0);
  const dirs = Array.from({ length: n }, (_, i) => {
    const a = angle + (2 * Math.PI * i) / n;
    return [Math.cos(a), Math.sin(a), 0];
  });
  let speeds;
  if (n === 1) {
    speeds = [0];
  } else if (n === 2) {
    const [m1, m2] = products.map(mass);
    if (m1 === 0 || m2 === 0) speeds = [m1 === 0 ? 1 : 0.06, m2 === 0 ? 1 : 0.06];
    else speeds = [m2 / (m1 + m2), m1 / (m1 + m2)];
  } else {
    speeds = products.map((p) => (mass(p) > 0 ? 1 / mass(p) : 1));
  }
  const max = Math.max(...speeds) || 1;
  return dirs.map((dir, i) => ({ dir, speed: speeds[i] / max }));
}

/** Cycle timing at speed 1 (seconds): approach → flash → products → rest. */
export const PHASES = [
  ["approach", 2.2],
  ["flash", 0.45],
  ["products", 2.8],
  ["rest", 0.55],
];
export const CYCLE_SECONDS = PHASES.reduce((s, [, d]) => s + d, 0);

/** Phase and progress (0–1) at animation time t (seconds, already scaled by the speed control). */
export function timeline(t) {
  const cycle = Math.floor(Math.max(t, 0) / CYCLE_SECONDS);
  let local = Math.max(t, 0) - cycle * CYCLE_SECONDS;
  for (const [phase, duration] of PHASES) {
    if (local < duration) return { phase, progress: local / duration, cycle };
    local -= duration;
  }
  return { phase: "rest", progress: 1, cycle };
}

/** Unit travel vector for a beam direction keyword ("right" = the beam travels to the right). */
export function beamVector(direction) {
  return { right: [1, 0, 0], left: [-1, 0, 0], up: [0, 1, 0], down: [0, -1, 0] }[direction] ?? [1, 0, 0];
}

/** Smooth 0→1 easing used for approach and departure. */
export function easeInOut(x) {
  const t = Math.min(Math.max(x, 0), 1);
  return t * t * (3 - 2 * t);
}

/** Golden-angle helper used to vary the product axis from cycle to cycle. */
export function cycleAngle(cycle) {
  return 0.35 + cycle * GOLDEN;
}
