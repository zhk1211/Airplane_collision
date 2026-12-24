import * as THREE from 'three';
import { IntactBayPane } from '../scene/HangarBuilder';

export interface Phase2ShardMeta {
  id: number;
  bayKey: string;
  thickness: number;
  poly2d: Array<[number, number]>;
}

export interface Phase2GlassReplayData {
  fps: number;
  startTime: number;
  endTime: number;
  coveredBays: string[];
  shards: Phase2ShardMeta[];
  // Per frame: [state, x, y, z, qx, qy, qz, qw]
  frames: Array<Array<[number, number, number, number, number, number, number, number]>>;
}

interface ShardNode {
  meta: Phase2ShardMeta;
  mesh: THREE.Mesh;
  edgeLines: THREE.LineSegments;
}

export class Phase2GlassReplay {
  public readonly root = new THREE.Group();
  public readonly coveredBays: Set<string>;
  private readonly data: Phase2GlassReplayData;
  private readonly shardNodes: ShardNode[] = [];
  private readonly bayMap = new Map<string, ShardNode[]>();
  private readonly intactBayPanes: IntactBayPane[];

  private readonly flyingGlassMat: THREE.MeshPhysicalMaterial;
  private readonly crackedGlassMat: THREE.MeshPhysicalMaterial;
  private readonly crackLineMat: THREE.LineBasicMaterial;

  private readonly tmpPosA = new THREE.Vector3();
  private readonly tmpPosB = new THREE.Vector3();
  private readonly tmpQuatA = new THREE.Quaternion();
  private readonly tmpQuatB = new THREE.Quaternion();

  constructor(data: Phase2GlassReplayData, intactBayPanes: IntactBayPane[]) {
    this.data = data;
    this.coveredBays = new Set(data.coveredBays);
    this.intactBayPanes = intactBayPanes;
    this.root.name = 'Phase2_CDMPM_Voronoi_Glass';

    this.flyingGlassMat = new THREE.MeshPhysicalMaterial({
      color: '#d8f0ff',
      emissive: '#38bdf8',
      emissiveIntensity: 0.16,
      roughness: 0.04,
      metalness: 0.06,
      transmission: 0.80,
      thickness: 0.045,
      ior: 1.52,
      transparent: true,
      opacity: 0.44,
      reflectivity: 1.0,
      clearcoat: 1.0,
      clearcoatRoughness: 0.02,
      envMapIntensity: 3.8,
      side: THREE.DoubleSide,
    });

    this.crackedGlassMat = new THREE.MeshPhysicalMaterial({
      color: '#e8f6ff',
      emissive: '#93c5fd',
      emissiveIntensity: 0.45,
      roughness: 0.14,
      metalness: 0.05,
      ior: 1.52,
      transparent: true,
      opacity: 0.72,
      clearcoat: 0.9,
      envMapIntensity: 2.8,
      side: THREE.DoubleSide,
    });

    this.crackLineMat = new THREE.LineBasicMaterial({
      color: '#ffffff',
      transparent: true,
      opacity: 0.96,
    });

    for (const s of data.shards) {
      const shape = new THREE.Shape();
      s.poly2d.forEach(([px, py], idx) => {
        if (idx === 0) shape.moveTo(px, py);
        else shape.lineTo(px, py);
      });
      shape.closePath();

      const depth = Math.max(0.025, s.thickness);
      const geo = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false });
      geo.translate(0, 0, -depth * 0.5);

      const mesh = new THREE.Mesh(geo, this.flyingGlassMat);
      mesh.visible = false;
      mesh.castShadow = true;

      const edgesGeo = new THREE.EdgesGeometry(geo, 22);
      const edgeLines = new THREE.LineSegments(edgesGeo, this.crackLineMat);
      edgeLines.visible = false;
      mesh.add(edgeLines);

      this.root.add(mesh);
      const node: ShardNode = { meta: s, mesh, edgeLines };
      this.shardNodes.push(node);

      const list = this.bayMap.get(s.bayKey) ?? [];
      list.push(node);
      this.bayMap.set(s.bayKey, list);
    }

    this.reset();
  }

  public reset(): void {
    for (const node of this.shardNodes) {
      node.mesh.visible = false;
      node.edgeLines.visible = false;
    }
  }

  public setWireframe(enabled: boolean): void {
    this.flyingGlassMat.wireframe = enabled;
    this.crackedGlassMat.wireframe = enabled;
  }

  public update(simTime: number): void {
    const { fps, startTime, frames } = this.data;
    if (frames.length === 0) return;

    if (simTime < startTime) {
      for (const node of this.shardNodes) {
        node.mesh.visible = false;
        node.edgeLines.visible = false;
      }
      return;
    }

    const rawIdx = (simTime - startTime) * fps;
    const f0 = Math.max(0, Math.min(frames.length - 1, Math.floor(rawIdx)));
    const f1 = Math.max(0, Math.min(frames.length - 1, f0 + 1));
    const alpha = f0 === f1 ? 0 : Math.max(0, Math.min(1, rawIdx - f0));

    const frameA = frames[f0];
    const frameB = frames[f1];

    // Determine which covered bays have entered cracked/detached state
    const activeBays = new Set<string>();
    for (let i = 0; i < this.shardNodes.length; i++) {
      const stateA = frameA[i][0];
      const stateB = frameB[i][0];
      if (stateA >= 1 || stateB >= 1) {
        activeBays.add(this.shardNodes[i].meta.bayKey);
      }
    }

    // Hide Phase 1 seamless intact bay pane as soon as Phase 2 CD-MPM cracks reach that bay
    for (const bp of this.intactBayPanes) {
      if (this.coveredBays.has(bp.bayKey)) {
        bp.mesh.visible = !activeBays.has(bp.bayKey);
      }
    }

    for (let i = 0; i < this.shardNodes.length; i++) {
      const node = this.shardNodes[i];
      const bayActive = activeBays.has(node.meta.bayKey);
      if (!bayActive) {
        node.mesh.visible = false;
        node.edgeLines.visible = false;
        continue;
      }

      const a = frameA[i];
      const b = frameB[i];
      const st = alpha > 0.5 ? b[0] : a[0];

      node.mesh.visible = true;
      node.mesh.material = st === 1 ? this.crackedGlassMat : this.flyingGlassMat;
      node.edgeLines.visible = st >= 1;

      this.tmpPosA.set(a[1], a[2], a[3]);
      this.tmpPosB.set(b[1], b[2], b[3]);
      node.mesh.position.lerpVectors(this.tmpPosA, this.tmpPosB, alpha);

      this.tmpQuatA.set(a[4], a[5], a[6], a[7]);
      this.tmpQuatB.set(b[4], b[5], b[6], b[7]);
      node.mesh.quaternion.slerpQuaternions(this.tmpQuatA, this.tmpQuatB, alpha);
    }
  }
}

export async function loadPhase2GlassReplay(
  intactBayPanes: IntactBayPane[],
  url = '/phase2_glass_replay.json'
): Promise<Phase2GlassReplay | null> {
  try {
    const resp = await fetch(url);
    if (!resp.ok) return null;
    const data = (await resp.json()) as Phase2GlassReplayData;
    if (!data || !Array.isArray(data.shards) || !Array.isArray(data.frames) || data.frames.length === 0) {
      return null;
    }
    return new Phase2GlassReplay(data, intactBayPanes);
  } catch {
    return null;
  }
}
