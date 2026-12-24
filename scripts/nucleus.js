// Three.js nucleus: instanced proton and neutron spheres plus a soft halo. Illustrative only:
// the packing is a pleasing arrangement of the correct numbers of nucleons, not nuclear structure.

import * as THREE from "three";

import { nucleonLayout, nucleusRadius } from "./scene-math.js";

const NUCLEON_GEOMETRY = new THREE.SphereGeometry(1, 24, 16);
const HALO_GEOMETRY = new THREE.SphereGeometry(1, 32, 16);

function nucleonMaterial(color) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.42, metalness: 0.05, transparent: true, opacity: 1 });
}

/**
 * @param {{protons:number, neutrons:number, visualScale?:number, protonColor:string, neutronColor:string,
 *          tint?:string|null, halo?:boolean, maxDrawn?:number}} spec
 */
export function createNucleus({ protons, neutrons, visualScale = 1, protonColor, neutronColor, tint = null, halo = true, maxDrawn = 300 }) {
  const layout = nucleonLayout(protons, neutrons, { maxDrawn });
  const radius = nucleusRadius(protons + neutrons, visualScale);
  const group = new THREE.Group();
  const materials = { proton: nucleonMaterial(protonColor), neutron: nucleonMaterial(neutronColor) };
  const counts = { proton: layout.isProton.filter(Boolean).length };
  counts.neutron = layout.drawn - counts.proton;

  const meshes = {};
  const matrix = new THREE.Matrix4();
  const quaternion = new THREE.Quaternion();
  const size = layout.nucleonRadius * radius;
  const scale = new THREE.Vector3(size, size, size);
  for (const kind of ["proton", "neutron"]) {
    if (counts[kind] === 0) continue;
    const mesh = new THREE.InstancedMesh(NUCLEON_GEOMETRY, materials[kind], counts[kind]);
    let k = 0;
    layout.positions.forEach((p, i) => {
      if (layout.isProton[i] !== (kind === "proton")) return;
      matrix.compose(new THREE.Vector3(p[0] * radius, p[1] * radius, p[2] * radius), quaternion, scale);
      mesh.setMatrixAt(k, matrix);
      k += 1;
    });
    mesh.instanceMatrix.needsUpdate = true;
    meshes[kind] = mesh;
    group.add(mesh);
  }

  let haloMesh = null;
  if (halo) {
    haloMesh = new THREE.Mesh(
      HALO_GEOMETRY,
      new THREE.MeshBasicMaterial({ color: tint ?? protonColor, transparent: true, opacity: 0.16, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    haloMesh.scale.setScalar(radius * 1.45);
    group.add(haloMesh);
  }

  return {
    group,
    radius,
    truncated: layout.truncated,
    setTint(color) {
      if (haloMesh) haloMesh.material.color.set(color);
    },
    setOpacity(alpha) {
      materials.proton.opacity = alpha;
      materials.neutron.opacity = alpha;
      if (haloMesh) haloMesh.material.opacity = 0.16 * alpha;
      group.visible = alpha > 0.01;
    },
    dispose() {
      Object.values(meshes).forEach((m) => m.dispose());
      materials.proton.dispose();
      materials.neutron.dispose();
      haloMesh?.material.dispose();
    },
  };
}

/** A photon drawn as a short glowing streak along `axis` (a unit THREE.Vector3). */
export function createPhoton(color, axis) {
  const material = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false });
  const mesh = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.7, 4, 8), material);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis.clone().normalize());
  const group = new THREE.Group();
  group.add(mesh);
  return {
    group,
    radius: 0.4,
    setOpacity(alpha) {
      material.opacity = 0.95 * alpha;
      group.visible = alpha > 0.01;
    },
    dispose() {
      mesh.geometry.dispose();
      material.dispose();
    },
  };
}
