import * as THREE from 'three';
import { Reflector } from 'three/examples/jsm/objects/Reflector.js';
import { createWetTarmacTextures } from './ProceduralTextures';

export interface TarmacBuildResult {
  root: THREE.Group;
  reflector: Reflector;
}

/**
 * Builds the signature Tenet-inspired wet reflective airport tarmac:
 * - Real-time planar Reflector at y = 0.0 for crisp reflections of aircraft,
 *   hangar lights, shattering glass, sparks, and fire.
 * - Semi-transparent textured wet asphalt + puddle roughness overlay at y = 0.015.
 * - Crisp painted airport apron lines (yellow taxiway centerline, white edge lines,
 *   and red safety clearance box in front of Hangar 04).
 */
export function buildWetTarmac(): TarmacBuildResult {
  const root = new THREE.Group();
  root.name = 'WetTarmac';

  // 1. High-Res 2048x2048 Real-Time Planar Mirror Reflector (deep midnight wet tint)
  const reflectorGeo = new THREE.PlaneGeometry(180, 140);
  const reflector = new Reflector(reflectorGeo, {
    clipBias: 0.004,
    textureWidth: 2048,
    textureHeight: 2048,
    color: 0x293342,
  });
  reflector.rotation.x = -Math.PI / 2;
  reflector.position.set(0, 0.0, -8);
  root.add(reflector);

  // 2. Textured wet asphalt overlay (dark wet charcoal concrete lets golden fire reflections pop cleanly!)
  const tex = createWetTarmacTextures();
  const asphaltMat = new THREE.MeshStandardMaterial({
    map: tex.map,
    bumpMap: tex.bumpMap,
    bumpScale: 0.04,
    roughnessMap: tex.roughnessMap,
    roughness: 0.85,
    metalness: 0.02,
    envMapIntensity: 0.08,
    transparent: true,
    opacity: 0.76,
  });

  const asphaltPlane = new THREE.Mesh(new THREE.PlaneGeometry(180, 140), asphaltMat);
  asphaltPlane.rotation.x = -Math.PI / 2;
  asphaltPlane.position.set(0, 0.018, -8);
  asphaltPlane.receiveShadow = true;
  root.add(asphaltPlane);

  // 3. Painted Airport Apron Markings (subtle weathered paint)
  const whiteLineMat = new THREE.MeshStandardMaterial({
    color: '#cbd5e1',
    roughness: 0.52,
    metalness: 0.08,
    transparent: true,
    opacity: 0.78,
  });

  const yellowLineMat = new THREE.MeshStandardMaterial({
    color: '#d99b1e',
    roughness: 0.52,
    metalness: 0.08,
    transparent: true,
    opacity: 0.85,
  });

  const redLineMat = new THREE.MeshStandardMaterial({
    color: '#992b2b',
    roughness: 0.58,
    metalness: 0.05,
    transparent: true,
    opacity: 0.65,
  });

  // Foreground twin white apron boundary lines (parallel to hangar facade)
  for (const lz of [2.4, 3.1]) {
    const line = new THREE.Mesh(new THREE.PlaneGeometry(120, 0.16), whiteLineMat);
    line.rotation.x = -Math.PI / 2;
    line.position.set(0, 0.026, lz);
    root.add(line);
  }

  // Yellow taxiway lead-in centerline curving/angling toward Hangar 04
  const taxiLine = new THREE.Mesh(new THREE.PlaneGeometry(58, 0.24), yellowLineMat);
  taxiLine.rotation.x = -Math.PI / 2;
  taxiLine.rotation.z = 0.29; // Matches aircraft approach angle!
  taxiLine.position.set(-14.5, 0.028, -9.8);
  root.add(taxiLine);

  // Red hangar clearance line right in front of the glass facade
  const clearanceLine = new THREE.Mesh(new THREE.PlaneGeometry(24, 0.22), redLineMat);
  clearanceLine.rotation.x = -Math.PI / 2;
  clearanceLine.position.set(2.0, 0.027, -14.8);
  root.add(clearanceLine);

  return { root, reflector };
}
