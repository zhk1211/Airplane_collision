import * as THREE from 'three';
import { Reflector } from 'three/examples/jsm/objects/Reflector.js';
import { createWetTarmacTextures } from './ProceduralTextures';

export interface TarmacBuildResult {
  root: THREE.Group;
  reflector: Reflector;
}

/**
 * Full Airport-Scale Reflective Wet Tarmac (280m x 260m):
 * - 2048x2048 Real-Time Planar Reflector for crisp golden fireball & fuselage reflections
 * - Dark wet charcoal asphalt overlay with organic puddle roughness
 * - Straight 90-degree head-on yellow taxiway centerline leading into Hangar 04
 */
export function buildWetTarmac(): TarmacBuildResult {
  const root = new THREE.Group();
  root.name = 'WetTarmac';

  // 1. High-Res 2048x2048 Real-Time Planar Mirror Reflector
  const reflectorGeo = new THREE.PlaneGeometry(280, 260);
  const reflector = new Reflector(reflectorGeo, {
    clipBias: 0.005,
    textureWidth: 2048,
    textureHeight: 2048,
    color: 0x26303d,
  });
  reflector.rotation.x = -Math.PI / 2;
  reflector.position.set(0, 0.0, 25);
  root.add(reflector);

  // 2. Dark wet asphalt overlay
  const tex = createWetTarmacTextures();
  tex.map.repeat.set(14, 14);
  tex.bumpMap.repeat.set(14, 14);
  tex.roughnessMap.repeat.set(14, 14);

  const asphaltMat = new THREE.MeshStandardMaterial({
    map: tex.map,
    bumpMap: tex.bumpMap,
    bumpScale: 0.045,
    roughnessMap: tex.roughnessMap,
    roughness: 0.86,
    metalness: 0.02,
    envMapIntensity: 0.08,
    transparent: true,
    opacity: 0.76,
  });

  const asphaltPlane = new THREE.Mesh(new THREE.PlaneGeometry(280, 260), asphaltMat);
  asphaltPlane.rotation.x = -Math.PI / 2;
  asphaltPlane.position.set(0, 0.02, 25);
  asphaltPlane.receiveShadow = true;
  root.add(asphaltPlane);

  // 3. Painted Airport Apron Markings
  const whiteLineMat = new THREE.MeshStandardMaterial({
    color: '#cbd5e1',
    roughness: 0.58,
    metalness: 0.05,
    transparent: true,
    opacity: 0.72,
  });

  const yellowLineMat = new THREE.MeshStandardMaterial({
    color: '#d99b1e',
    roughness: 0.58,
    metalness: 0.05,
    transparent: true,
    opacity: 0.85,
  });

  const redLineMat = new THREE.MeshStandardMaterial({
    color: '#992b2b',
    roughness: 0.62,
    metalness: 0.05,
    transparent: true,
    opacity: 0.65,
  });

  // Straight 90-degree head-on yellow taxiway lead-in centerline along x = 0!
  const taxiLine = new THREE.Mesh(new THREE.PlaneGeometry(0.32, 130), yellowLineMat);
  taxiLine.rotation.x = -Math.PI / 2;
  taxiLine.position.set(0, 0.03, 45);
  root.add(taxiLine);

  // Twin apron boundary lines parallel to the hangar facade
  for (const lz of [4.0, 5.2]) {
    const line = new THREE.Mesh(new THREE.PlaneGeometry(180, 0.22), whiteLineMat);
    line.rotation.x = -Math.PI / 2;
    line.position.set(0, 0.028, lz);
    root.add(line);
  }

  // Red hangar clearance line in front of Hangar 04
  const clearanceLine = new THREE.Mesh(new THREE.PlaneGeometry(42, 0.28), redLineMat);
  clearanceLine.rotation.x = -Math.PI / 2;
  clearanceLine.position.set(0, 0.029, -15.5);
  root.add(clearanceLine);

  return { root, reflector };
}
