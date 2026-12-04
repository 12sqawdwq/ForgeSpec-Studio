import { Bounds, Environment, Grid, Lightformer, OrbitControls, useBounds, useGLTF } from "@react-three/drei";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { Box, Crosshair, ExternalLink, Maximize, PencilRuler, RotateCcw, XCircle } from "lucide-react";
import { Component, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { usePrefs } from "../prefs";
import { ASSEMBLY } from "./AssemblyTree";
import { Spinner } from "./ui";

type BoundsApi = ReturnType<typeof useBounds>;

// Cards docked over the viewer cover its left and right edges (--inset-l / --inset-r on .viewer).
// Shifting the camera's view window centres the model in the visible gap, and the gap's aspect
// makes <Bounds> fit the model to the gap instead of the whole canvas.
function ViewInset({ left, right }: { left: number; right: number }) {
  const camera = useThree((s) => s.camera);
  const size = useThree((s) => s.size);
  const invalidate = useThree((s) => s.invalidate);
  useLayoutEffect(() => {
    if (!(camera instanceof THREE.PerspectiveCamera)) return;
    const gap = size.width - left - right;
    if (left + right > 0 && gap > 160) {
      camera.aspect = gap / size.height;
      camera.setViewOffset(gap, size.height, -left, 0, size.width, size.height);
    } else {
      camera.aspect = size.width / size.height;
      camera.clearViewOffset();
    }
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, size, left, right, invalidate]);
  return null;
}

function useInsets(ref: React.RefObject<HTMLDivElement | null>) {
  const [insets, setInsets] = useState({ left: 0, right: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => {
      const cs = getComputedStyle(el);
      const left = parseFloat(cs.getPropertyValue("--inset-l")) || 0;
      const right = parseFloat(cs.getPropertyValue("--inset-r")) || 0;
      setInsets((prev) => (prev.left === left && prev.right === right ? prev : { left, right }));
    };
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return insets;
}

interface PickableMesh {
  mesh: THREE.Mesh;
  instanceId: string | null;
  material: THREE.MeshStandardMaterial;
  baseColor: THREE.Color;
}

// GLB convention: mesh nodes are named "<instanceId>" or "<instanceId>#<n>".
// Walk up from the hit object because loaders may wrap a node's mesh in a group.
function instanceOf(obj: THREE.Object3D | null, ids: Set<string>): string | null {
  for (let o = obj; o; o = o.parent) {
    const base = o.name.split("#")[0];
    if (ids.has(base)) return base;
  }
  return null;
}

function Model({
  url,
  instanceIds,
  selected,
  hovered,
  onSelect,
  onHover,
  onLoaded,
  boundsRef,
  edgeColor,
  selectColor,
  hoverColor,
}: {
  url: string;
  instanceIds: string[];
  selected: string;
  hovered: string | null;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  onLoaded: (box: THREE.Box3) => void;
  boundsRef: React.RefObject<BoundsApi | null>;
  edgeColor: string;
  selectColor: string;
  hoverColor: string;
}) {
  const gltf = useGLTF(url);
  const invalidate = useThree((s) => s.invalidate);
  const ids = useMemo(() => new Set(instanceIds), [instanceIds]);

  const { scene, meshes, edges } = useMemo(() => {
    const scene = gltf.scene.clone(true);
    const meshes: PickableMesh[] = [];
    const edges: THREE.LineBasicMaterial = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.5 });
    scene.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return;
      const src = Array.isArray(o.material) ? o.material[0] : o.material;
      const material =
        src instanceof THREE.MeshStandardMaterial ? src.clone() : new THREE.MeshStandardMaterial({ color: 0xb0b8c0, metalness: 0.4, roughness: 0.5 });
      o.material = material;
      const line = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, 28), edges);
      line.raycast = () => {};
      o.add(line);
      meshes.push({ mesh: o, instanceId: instanceOf(o, ids), material, baseColor: material.color.clone() });
    });
    return { scene, meshes, edges };
  }, [gltf, ids]);

  useEffect(() => {
    edges.color.set(edgeColor);
    invalidate();
  }, [edges, edgeColor, invalidate]);

  useEffect(() => {
    onLoaded(new THREE.Box3().setFromObject(scene));
    // Report bounds once per loaded scene; onLoaded is a fresh closure on every render.
  }, [scene]);

  useEffect(() => {
    const focus = selected !== ASSEMBLY;
    for (const m of meshes) {
      const isSel = focus && m.instanceId === selected;
      const isHover = m.instanceId !== null && m.instanceId === hovered;
      const dim = focus && !isSel && !isHover;
      m.material.emissive.set(isSel ? selectColor : isHover ? hoverColor : 0);
      m.material.emissiveIntensity = isSel ? 0.28 : isHover ? 0.18 : 0;
      m.material.transparent = dim;
      m.material.opacity = dim ? 0.22 : 1;
      m.material.depthWrite = !dim;
      m.material.needsUpdate = true;
    }
    invalidate();
  }, [meshes, selected, hovered, selectColor, hoverColor, invalidate]);

  const pick = (e: ThreeEvent<MouseEvent | PointerEvent>) => instanceOf(e.object, ids);

  return (
    <primitive
      object={scene}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        if (e.delta > 4) return; // a drag, not a click
        e.stopPropagation();
        const id = pick(e);
        if (id) onSelect(id);
      }}
      onDoubleClick={(e: ThreeEvent<MouseEvent>) => {
        e.stopPropagation();
        const id = pick(e);
        if (!id || !boundsRef.current) return;
        const box = new THREE.Box3();
        for (const m of meshes) if (m.instanceId === id) box.expandByObject(m.mesh);
        boundsRef.current.refresh(box).fit();
      }}
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        e.stopPropagation();
        const id = pick(e);
        onHover(id);
        document.body.style.cursor = id ? "pointer" : "";
      }}
      onPointerOut={() => {
        onHover(null);
        document.body.style.cursor = "";
      }}
    />
  );
}

function BoundsBridge({ apiRef }: { apiRef: React.RefObject<BoundsApi | null> }) {
  const api = useBounds();
  useEffect(() => {
    apiRef.current = api;
  }, [api, apiRef]);
  return null;
}

class ModelBoundary extends Component<{ onError: (e: Error) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error) {
    this.props.onError(error);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export function Viewer({
  glbUrl,
  busy,
  instanceIds,
  selected,
  hovered,
  onSelect,
  onHover,
  sketch,
  bboxMm,
  drawingUrl,
  studio = false,
}: {
  glbUrl: string | null;
  busy: boolean;
  instanceIds: string[];
  selected: string;
  hovered: string | null;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  sketch: ReactNode;
  bboxMm?: [number, number, number];
  drawingUrl?: string | null;
  studio?: boolean;
}) {
  const { t, themeDef } = usePrefs();
  const palette = themeDef.viewer;
  const boundsRef = useRef<BoundsApi | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const insets = useInsets(rootRef);
  const [loadedUrl, setLoadedUrl] = useState<string | null>(null);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [floorY, setFloorY] = useState(0);
  const [gridScale, setGridScale] = useState(0.01);
  const [mode, setMode] = useState<"3d" | "2d">("3d");
  const drawing = mode === "2d" && drawingUrl ? drawingUrl : null;

  const state = !glbUrl ? "sketch" : failedUrl === glbUrl ? "error" : loadedUrl === glbUrl ? "ready" : "loading";

  const fit = () => boundsRef.current?.refresh().clip().fit();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)) onSelect(ASSEMBLY);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onSelect]);

  return (
    <div ref={rootRef} className={`viewer viewer-${state}`} data-model-state={state} data-selected={selected}>
      {glbUrl && (
        <Canvas
          className="viewer-canvas"
          frameloop="demand"
          dpr={[1, 2]}
          camera={{ position: [0.13, 0.1, 0.16], fov: 32, near: 0.001, far: 20 }}
          gl={{ antialias: true, preserveDrawingBuffer: true }}
          onCreated={({ gl }) => {
            gl.toneMapping = THREE.ACESFilmicToneMapping;
            gl.toneMappingExposure = 1.05;
          }}
        >
          <hemisphereLight args={[palette.sky, palette.ground, palette.light]} />
          {studio && <Environment resolution={64} frames={1}>
            <color attach="background" args={["#b6b6b6"]} />
            <Lightformer position={[0, 3, 0]} rotation-x={Math.PI / 2} scale={[5, 5, 1]} intensity={3} />
            <Lightformer position={[0, 0, -3]} scale={[1, 6, 1]} intensity={4} />
          </Environment>}
          <ViewInset left={insets.left} right={insets.right} />
          <directionalLight position={[3, 5, 2]} intensity={2.2} />
          <directionalLight position={[-4, 2, -3]} intensity={0.8} />
          <Suspense fallback={null}>
            <ModelBoundary key={`${glbUrl}:${attempt}`} onError={() => setFailedUrl(glbUrl)}>
              <Bounds fit clip observe margin={1.3} maxDuration={0.5}>
                <BoundsBridge apiRef={boundsRef} />
                <Model
                  url={glbUrl}
                  instanceIds={instanceIds}
                  selected={selected}
                  hovered={hovered}
                  onSelect={onSelect}
                  onHover={onHover}
                  boundsRef={boundsRef}
                  edgeColor={palette.edge}
                  selectColor={palette.select}
                  hoverColor={palette.hover}
                  onLoaded={(box) => {
                    setLoadedUrl(glbUrl);
                    setFloorY(box.min.y - 0.0005);
                    const size = box.getSize(new THREE.Vector3()).length();
                    setGridScale(size > 1 ? 0.1 : size > 0.3 ? 0.05 : 0.01);
                  }}
                />
              </Bounds>
            </ModelBoundary>
          </Suspense>
          {!studio && <Grid
            position={[0, floorY, 0]}
            cellSize={gridScale}
            sectionSize={gridScale * 5}
            cellThickness={0.6}
            sectionThickness={1}
            cellColor={palette.cell}
            sectionColor={palette.section}
            fadeDistance={gridScale * 60}
            fadeStrength={1.5}
            infiniteGrid
          />}
          <OrbitControls makeDefault enableDamping dampingFactor={0.12} />
        </Canvas>
      )}

      {state === "sketch" && <div className="viewer-sketch">{sketch}</div>}

      {state === "loading" && (
        <div className="viewer-overlay">
          <Spinner size={18} /> {t.loadingModel}
        </div>
      )}
      {state === "error" && (
        <div className="viewer-overlay viewer-error" role="alert">
          <XCircle size={18} aria-hidden /> {t.modelError}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              if (glbUrl) useGLTF.clear(glbUrl);
              setFailedUrl(null);
              setAttempt((a) => a + 1);
            }}
          >
            <RotateCcw size={13} aria-hidden /> {t.retry}
          </button>
        </div>
      )}
      {busy && (
        <div className="viewer-busy" role="status">
          <Spinner size={14} /> {t.buildingOverlay}
        </div>
      )}

      {(studio || drawingUrl) && (
        <div className="viewer-mode" role="tablist" aria-label={t.viewMode}>
          <button type="button" role="tab" aria-selected={!drawing} className={!drawing ? "on" : ""} onClick={() => setMode("3d")}>
            <Box size={13} aria-hidden /> {t.model3d}
          </button>
          <button type="button" role="tab" disabled={!drawingUrl} aria-selected={!!drawing} className={drawing ? "on" : ""} onClick={() => setMode("2d")}>
            <PencilRuler size={13} aria-hidden /> {t.drawing2d}
          </button>
        </div>
      )}
      {drawing && (
        <div className="viewer-drawing">
          <img src={drawing} alt={t.drawing2d} />
          <a className="btn btn-sm viewer-drawing-open" href={drawing} target="_blank" rel="noreferrer">
            <ExternalLink size={13} aria-hidden /> {t.openFull}
          </a>
        </div>
      )}

      <div className="viewer-tools" hidden={!!drawing}>
        <button type="button" className="icon-btn" onClick={fit} disabled={state !== "ready"} title={t.fit} aria-label={t.fit}>
          <Maximize size={15} />
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => onSelect(ASSEMBLY)}
          disabled={selected === ASSEMBLY}
          title={`${t.clearSelection} (Esc)`}
          aria-label={t.clearSelection}
        >
          <Crosshair size={15} />
        </button>
      </div>
      {state === "ready" && bboxMm && (
        <div className="viewer-legend mono num">
          {t.bbox} {bboxMm.map((v) => (Number.isInteger(v) ? v : v.toFixed(1))).join(" × ")} mm
        </div>
      )}
    </div>
  );
}
