// Three.js conceptual beam: a glowing guide line, drifting sparks and one incident particle per
// cycle. Width, glow and speed are purely visual and describe no real beam.

import * as THREE from "three";

import { createNucleus, createPhoton } from "./nucleus.js";
import { beamVector, easeInOut } from "./scene-math.js";

const SPARKS = 60;

export function createBeam({ direction, color, width, intensity, particle, protonColor, neutronColor, targetRadius, length }) {
  const travel = new THREE.Vector3(...beamVector(direction));
  const group = new THREE.Group();

  // Glow guide: a thin core and a wider halo cylinder along the path, ending at the nucleus surface.
  const pathLength = length;
  const coreMaterial = new THREE.MeshBasicMaterial({ color, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
  const glowMaterial = coreMaterial.clone();
  const core = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, pathLength, 16, 1, true), coreMaterial);
  const glow = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, pathLength, 24, 1, true), glowMaterial);
  const along = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), travel);
  const centre = travel.clone().multiplyScalar(-(targetRadius * 1.1 + pathLength / 2));
  for (const m of [core, glow]) {
    m.quaternion.copy(along);
    m.position.copy(centre);
    group.add(m);
  }

  // Drifting sparks show the direction of travel.
  const sparkPositions = new Float32Array(SPARKS * 3);
  const sparkPhase = Float32Array.from({ length: SPARKS }, (_, i) => (i * 0.618034) % 1);
  const sparkGeometry = new THREE.BufferGeometry();
  sparkGeometry.setAttribute("position", new THREE.BufferAttribute(sparkPositions, 3));
  const sparkMaterial = new THREE.PointsMaterial({ color, size: 0.09, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true });
  const sparks = new THREE.Points(sparkGeometry, sparkMaterial);
  group.add(sparks);

  // The incident particle: a small nucleon cluster, or a photon streak.
  const projectile =
    particle.A > 0
      ? createNucleus({ protons: particle.Z, neutrons: particle.A - particle.Z, visualScale: 0.75, protonColor, neutronColor, tint: color, halo: true })
      : createPhoton(color, travel);
  group.add(projectile.group);
  // Sparks enter from beyond the frame; the incident particle starts inside it (≈70 % of the
  // way out) so that it is visible while the animation is stopped.
  const start = travel.clone().multiplyScalar(-(targetRadius + pathLength));
  const contact = travel.clone().multiplyScalar(-(targetRadius + projectile.radius * 0.9));
  const projectileStart = contact.clone().lerp(start, 0.7);
  const perpendicular = new THREE.Vector3(-travel.y, travel.x, 0);

  let style = { width, intensity };
  function applyStyle() {
    const r = 0.025 * style.width;
    core.scale.set(r, 1, r);
    glow.scale.set(r * 3.2, 1, r * 3.2);
    coreMaterial.opacity = 0.25 + 0.6 * style.intensity;
    glowMaterial.opacity = 0.05 + 0.18 * style.intensity;
    sparkMaterial.opacity = 0.3 + 0.7 * style.intensity;
    sparkMaterial.size = 0.05 + 0.015 * style.width;
  }
  applyStyle();

  return {
    group,
    projectile,
    contact,
    /** Place sparks at stream time `t` (seconds) and the projectile at approach progress `p` (null = hidden). */
    update(t, p) {
      const spread = 0.02 * style.width;
      for (let i = 0; i < SPARKS; i += 1) {
        const s = (sparkPhase[i] + t * 0.35) % 1;
        const point = start.clone().lerp(contact, s).addScaledVector(perpendicular, Math.sin(i * 12.9898) * spread);
        sparkPositions.set([point.x, point.y, point.z], i * 3);
      }
      sparkGeometry.attributes.position.needsUpdate = true;
      if (p === null) {
        projectile.setOpacity(0);
      } else {
        projectile.setOpacity(1);
        projectile.group.position.copy(projectileStart).lerp(contact, easeInOut(p));
        projectile.group.rotation.z = t * 1.3;
        projectile.group.rotation.y = t * 0.9;
      }
    },
    setStyle({ color: c, width: w, intensity: k }) {
      coreMaterial.color.set(c);
      glowMaterial.color.set(c);
      sparkMaterial.color.set(c);
      projectile.setTint?.(c);
      style = { width: w, intensity: k };
      applyStyle();
    },
    dispose() {
      core.geometry.dispose();
      glow.geometry.dispose();
      coreMaterial.dispose();
      glowMaterial.dispose();
      sparkGeometry.dispose();
      sparkMaterial.dispose();
      projectile.dispose();
    },
  };
}
