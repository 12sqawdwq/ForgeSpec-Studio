// Builds the mock assembly (counterbored block + socket head cap screws) from three.js
// geometry and serializes it as GLB / binary STL without any DOM APIs.
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

export interface BlockModelParams {
  blockInstanceId: string;
  screwInstanceId: string | null; // null when the assembly has no screws
  length: number;
  width: number;
  height: number;
  edge: number;
  throughHole: number;
  cboreDiameter: number;
  cboreDepth: number;
  screwLength: number;
  headDiameter: number;
  headHeight: number;
  socket: number;
}

interface MeshDef {
  name: string;
  geometry: THREE.BufferGeometry;
  material: number;
}

interface NodeDef {
  name: string;
  mesh: number;
  translation: [number, number, number];
}

const MM = 0.001; // glTF units are meters

function rectShape(w: number, d: number) {
  const s = new THREE.Shape();
  s.moveTo(-w / 2, -d / 2);
  s.lineTo(w / 2, -d / 2);
  s.lineTo(w / 2, d / 2);
  s.lineTo(-w / 2, d / 2);
  s.closePath();
  return s;
}

function circlePath(cx: number, cy: number, r: number) {
  const p = new THREE.Path();
  p.absarc(cx, cy, r, 0, Math.PI * 2, true);
  return p;
}

// Extrudes a shape upward along +Y from y0 to y0 + depth.
function extrudeUp(shape: THREE.Shape, depth: number, y0: number) {
  const g = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, curveSegments: 40 });
  g.rotateX(-Math.PI / 2);
  g.translate(0, y0, 0);
  return g;
}

export function holeCenters(p: BlockModelParams): [number, number][] {
  const x = p.length / 2 - p.edge;
  const z = p.width / 2 - p.edge;
  return [
    [-x, -z],
    [x, -z],
    [x, z],
    [-x, z],
  ];
}

function buildScene(p: BlockModelParams) {
  const centers = holeCenters(p);
  const floor = p.height - p.cboreDepth;

  const lower = rectShape(p.length, p.width);
  // Shape Y maps to -Z after rotateX(-90deg), so negate z for the hole position.
  for (const [x, z] of centers) lower.holes.push(circlePath(x, -z, p.throughHole / 2));
  const upper = rectShape(p.length, p.width);
  for (const [x, z] of centers) upper.holes.push(circlePath(x, -z, p.cboreDiameter / 2));
  const block = mergeGeometries([extrudeUp(lower, floor, 0), extrudeUp(upper, p.cboreDepth, floor)])!;

  const meshes: MeshDef[] = [{ name: "block", geometry: block, material: 0 }];
  const nodes: NodeDef[] = [{ name: p.blockInstanceId, mesh: 0, translation: [0, 0, 0] }];

  if (p.screwInstanceId) {
    const socketDepth = Math.min(p.headHeight * 0.55, p.headHeight - 0.5);
    const headSolid = new THREE.Shape();
    headSolid.absarc(0, 0, p.headDiameter / 2, 0, Math.PI * 2, false);
    const headRing = new THREE.Shape();
    headRing.absarc(0, 0, p.headDiameter / 2, 0, Math.PI * 2, false);
    const hex = new THREE.Path();
    const r = p.socket / Math.sqrt(3);
    for (let i = 0; i < 6; i++) {
      const a = (Math.PI / 3) * i;
      if (i === 0) hex.moveTo(r * Math.cos(a), r * Math.sin(a));
      else hex.lineTo(r * Math.cos(a), r * Math.sin(a));
    }
    hex.closePath();
    headRing.holes.push(hex);
    const shank = new THREE.CylinderGeometry(3, 3, p.screwLength, 40, 1).toNonIndexed();
    shank.deleteAttribute("uv");
    shank.translate(0, -p.screwLength / 2, 0);
    const parts = [
      extrudeUp(headSolid, p.headHeight - socketDepth, 0),
      extrudeUp(headRing, socketDepth, p.headHeight - socketDepth),
    ];
    for (const g of parts) g.deleteAttribute("uv");
    const screw = mergeGeometries([...parts, shank])!;
    meshes.push({ name: "socket_head_cap_screw", geometry: screw, material: 1 });
    centers.forEach(([x, z], i) => {
      nodes.push({ name: `${p.screwInstanceId}#${i + 1}`, mesh: 1, translation: [x, floor, z] });
    });
  }
  for (const m of meshes) if (m.geometry.getAttribute("uv")) m.geometry.deleteAttribute("uv");
  return { meshes, nodes };
}

function pad4(n: number) {
  return (n + 3) & ~3;
}

export function buildGlb(p: BlockModelParams): Buffer {
  const { meshes, nodes } = buildScene(p);
  const chunks: Buffer[] = [];
  const bufferViews: object[] = [];
  const accessors: object[] = [];
  let offset = 0;

  function addFloatAccessor(arr: Float32Array, withBounds: boolean) {
    const buf = Buffer.from(arr.buffer, arr.byteOffset, arr.byteLength);
    const padded = pad4(buf.length);
    chunks.push(buf, Buffer.alloc(padded - buf.length));
    bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: buf.length, target: 34962 });
    offset += padded;
    const acc: Record<string, unknown> = {
      bufferView: bufferViews.length - 1,
      componentType: 5126,
      count: arr.length / 3,
      type: "VEC3",
    };
    if (withBounds) {
      const min = [Infinity, Infinity, Infinity];
      const max = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < arr.length; i += 3) {
        for (let k = 0; k < 3; k++) {
          min[k] = Math.min(min[k], arr[i + k]);
          max[k] = Math.max(max[k], arr[i + k]);
        }
      }
      acc.min = min;
      acc.max = max;
    }
    accessors.push(acc);
    return accessors.length - 1;
  }

  const gltfMeshes = meshes.map((m) => {
    const g = m.geometry.clone().scale(MM, MM, MM);
    const pos = addFloatAccessor(g.getAttribute("position").array as Float32Array, true);
    const nor = addFloatAccessor(g.getAttribute("normal").array as Float32Array, false);
    return { name: m.name, primitives: [{ attributes: { POSITION: pos, NORMAL: nor }, material: m.material }] };
  });

  const json = {
    asset: { version: "2.0", generator: "forgespec-workbench mock" },
    scene: 0,
    scenes: [{ name: "assembly", nodes: [0] }],
    nodes: [
      { name: "assembly", children: nodes.map((_, i) => i + 1) },
      ...nodes.map((n) => ({ name: n.name, mesh: n.mesh, translation: n.translation.map((v) => v * MM) })),
    ],
    meshes: gltfMeshes,
    materials: [
      { name: "aluminum_6061", pbrMetallicRoughness: { baseColorFactor: [0.74, 0.77, 0.8, 1], metallicFactor: 0.55, roughnessFactor: 0.42 } },
      { name: "steel_8_8_zinc", pbrMetallicRoughness: { baseColorFactor: [0.27, 0.29, 0.32, 1], metallicFactor: 0.8, roughnessFactor: 0.32 } },
    ],
    accessors,
    bufferViews,
    buffers: [{ byteLength: offset }],
  };

  const bin = Buffer.concat(chunks);
  let jsonBuf = Buffer.from(JSON.stringify(json), "utf8");
  jsonBuf = Buffer.concat([jsonBuf, Buffer.alloc(pad4(jsonBuf.length) - jsonBuf.length, 0x20)]);
  const header = Buffer.alloc(12);
  const total = 12 + 8 + jsonBuf.length + 8 + bin.length;
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(total, 8);
  const jsonHeader = Buffer.alloc(8);
  jsonHeader.writeUInt32LE(jsonBuf.length, 0);
  jsonHeader.writeUInt32LE(0x4e4f534a, 4);
  const binHeader = Buffer.alloc(8);
  binHeader.writeUInt32LE(bin.length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([header, jsonHeader, jsonBuf, binHeader, bin]);
}

export function buildStl(p: BlockModelParams): Buffer {
  const { meshes, nodes } = buildScene(p);
  const tris: number[] = [];
  for (const n of nodes) {
    const pos = meshes[n.mesh].geometry.getAttribute("position").array as Float32Array;
    for (let i = 0; i < pos.length; i += 3) {
      tris.push(pos[i] + n.translation[0], pos[i + 1] + n.translation[1], pos[i + 2] + n.translation[2]);
    }
  }
  const count = tris.length / 9;
  const out = Buffer.alloc(84 + count * 50);
  out.write("forgespec-workbench mock STL (mm)", 0, "ascii");
  out.writeUInt32LE(count, 80);
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  for (let t = 0; t < count; t++) {
    const o = 84 + t * 50;
    a.fromArray(tris, t * 9);
    b.fromArray(tris, t * 9 + 3);
    c.fromArray(tris, t * 9 + 6);
    const nrm = new THREE.Vector3().subVectors(c, b).cross(new THREE.Vector3().subVectors(a, b)).normalize();
    [nrm, a, b, c].forEach((v, k) => {
      out.writeFloatLE(v.x, o + k * 12);
      out.writeFloatLE(v.y, o + k * 12 + 4);
      out.writeFloatLE(v.z, o + k * 12 + 8);
    });
  }
  return out;
}
