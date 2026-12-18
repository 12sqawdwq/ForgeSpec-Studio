import { Bounds, Grid, OrbitControls, useBounds, useGLTF } from "@react-three/drei";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Box, Boxes, Crosshair, ExternalLink, Focus, Maximize, Pause, PencilRuler, Play, RotateCcw, StepBack, StepForward, XCircle } from "lucide-react";
import { Component, Suspense, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { usePrefs } from "../prefs";
import { ASSEMBLY } from "./AssemblyTree";
import { Spinner } from "./ui";

import "./ViewerLayers.css";

type Layer = { name: string; ids: string[] };
type FitRef = React.RefObject<(() => void) | null>;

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

// GLB convention: mesh nodes are named "<instanceId>" or "<instanceId>#<n>". GLTFLoader sanitizes
// node names (a nested "<sub>/<inner>" loses its slash), so ids are keyed by their sanitized form.
// Walk up from the hit object because loaders may wrap a node's mesh in a group.
function instanceOf(obj: THREE.Object3D | null, ids: Map<string, string>): string | null {
  for (let o = obj; o; o = o.parent) {
    const id = ids.get(o.name.split("#")[0]);
    if (id) return id;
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
  preview,
  fitRef,
  isolated,
  reveal,
  visibleIds,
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
  onLoaded: (url: string, box: THREE.Box3) => void;
  preview: boolean;
  fitRef: FitRef;
  isolated: string | null;
  reveal: number | null;
  visibleIds: Set<string> | null;
  edgeColor: string;
  selectColor: string;
  hoverColor: string;
}) {
  const deferred = useDeferredValue(url);
  const source = preview ? deferred : url;
  const gltf = useGLTF(source);
  const bounds = useBounds();
  const size = useThree((s) => s.size);
  const invalidate = useThree((s) => s.invalidate);
  const ids = useMemo(() => new Map(instanceIds.map((id) => [THREE.PropertyBinding.sanitizeNodeName(id), id])), [instanceIds]);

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
      // Three's raycaster also visits invisible meshes.
      const raycast = o.raycast;
      o.raycast = function (caster, hits) {
        if (this.visible) raycast.call(this, caster, hits);
      };
      if (!preview) {
        const line = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, 28), edges);
        line.raycast = () => {};
        o.add(line);
      }
      meshes.push({ mesh: o, instanceId: instanceOf(o, ids), material, baseColor: material.color.clone() });
    });
    return { scene, meshes, edges };
  }, [gltf, ids, preview]);

  useEffect(() => {
    edges.color.set(edgeColor);
    invalidate();
  }, [edges, edgeColor, invalidate]);

  useEffect(() => {
    onLoaded(source, new THREE.Box3().setFromObject(scene));
    // Report bounds once per loaded scene; onLoaded is a fresh closure on every render.
  }, [scene]);

  const stepping = visibleIds !== null;
  useLayoutEffect(() => {
    for (const { mesh, instanceId } of meshes) {
      mesh.visible = isolated ? instanceId === isolated : !visibleIds || (instanceId !== null && visibleIds.has(instanceId));
    }
    fitRef.current = () => {
      const box = new THREE.Box3();
      for (const { mesh } of meshes) if (mesh.visible) box.expandByObject(mesh);
      bounds.refresh(box).clip().fit();
      invalidate();
    };
    invalidate();
    return () => { fitRef.current = null; };
  }, [bounds, meshes, isolated, visibleIds, fitRef, invalidate]);

  const sweep = useRef<{ plane: THREE.Plane; box: THREE.Box3; elapsed: number } | null>(null);
  useLayoutEffect(() => {
    if (!isolated || reveal === null) return;
    const box = new THREE.Box3();
    const materials: THREE.Material[] = [edges];
    for (const { mesh, material } of meshes) {
      if (!mesh.visible) continue;
      box.expandByObject(mesh);
      materials.push(material);
    }
    if (box.isEmpty()) return;
    const plane = new THREE.Plane(new THREE.Vector3(0, -1, 0), box.min.y);
    for (const material of materials) material.clippingPlanes = [plane];
    sweep.current = { plane, box, elapsed: 0 };
    invalidate();
    return () => {
      sweep.current = null;
      for (const material of materials) material.clippingPlanes = null;
      invalidate();
    };
  }, [isolated, reveal, meshes, edges, invalidate]);
  useFrame((_, delta) => {
    const current = sweep.current;
    if (!current) return;
    current.elapsed += Math.min(delta, 0.4);
    const progress = Math.min(1, 0.12 + current.elapsed / 1.6);
    current.plane.constant = THREE.MathUtils.lerp(current.box.min.y, current.box.max.y, progress);
    if (progress < 1) invalidate();
    else {
      current.plane.constant = current.box.max.y + 1;
      sweep.current = null;
    }
  });

  // Keep a stable assembly frame between steps, including after a resize.
  useEffect(() => {
    if (isolated) fitRef.current?.();
    else bounds.refresh(scene).clip().fit();
    invalidate();
  }, [bounds, scene, isolated, stepping, size, fitRef, invalidate]);

  useEffect(() => {
    const focus = !isolated && selected !== ASSEMBLY && (!visibleIds || visibleIds.has(selected));
    for (const m of meshes) {
      const isSel = focus && m.instanceId === selected;
      const isHover = m.instanceId !== null && m.instanceId === hovered;
      const dim = focus && !isSel && !isHover;
      m.material.emissive.set(isHover ? hoverColor : selectColor);
      m.material.emissiveIntensity = isSel ? 0.28 : isHover ? 0.18 : isolated ? 0.055 : 0;
      m.material.transparent = dim;
      m.material.opacity = dim ? 0.22 : 1;
      m.material.depthWrite = !dim;
      m.material.needsUpdate = true;
    }
    invalidate();
  }, [meshes, selected, hovered, isolated, visibleIds, selectColor, hoverColor, invalidate]);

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
        if (!id) return;
        const box = new THREE.Box3();
        for (const m of meshes) if (m.instanceId === id) box.expandByObject(m.mesh);
        bounds.refresh(box).clip().fit();
        invalidate();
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
  preview = false,
  instanceIds,
  selected,
  hovered,
  onSelect,
  onHover,
  sketch,
  bboxMm,
  drawingUrl,
  layers,
}: {
  glbUrl: string | null;
  busy: boolean;
  preview?: boolean;
  instanceIds: string[];
  selected: string;
  hovered: string | null;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  sketch: ReactNode;
  bboxMm?: [number, number, number];
  drawingUrl?: string | null;
  layers?: Layer[];
}) {
  const { t, themeDef, lang } = usePrefs();
  const palette = themeDef.viewer;
  const fitRef = useRef<(() => void) | null>(null);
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

  const [reduced, setReduced] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  const [view, setView] = useState<"all" | "isolate" | number>("all");
  const [playing, setPlaying] = useState(false);
  const [reveal, setReveal] = useState(0);
  const count = layers?.length ?? 0;
  const enabled = state === "ready" && count > 0 && !drawing;
  const canIsolate = selected !== ASSEMBLY && instanceIds.includes(selected);
  const isolated = enabled && view === "isolate" && canIsolate ? selected : null;
  const step = enabled && typeof view === "number" ? view : 0;
  const visibleIds = useMemo(() => step && layers ? new Set(layers.slice(0, step).flatMap(layer => layer.ids)) : null, [layers, step]);

  useEffect(() => {
    setPlaying(false);
    setView("all");
  }, [glbUrl, count, enabled]);

  useEffect(() => {
    if (!canIsolate && view === "isolate") setView("all");
    if (canIsolate && typeof view === "number") {
      setPlaying(false);
      setView("all");
    }
  }, [canIsolate, view]);

  useEffect(() => {
    if (!playing || !step || step >= count) return;
    const timer = window.setTimeout(() => {
      setView(step + 1);
      if (step + 1 === count) setPlaying(false);
    }, 1600);
    return () => window.clearTimeout(timer);
  }, [playing, step, count]);

  const show = (next: "all" | "isolate" | number, play = false) => {
    setPlaying(play);
    setView(next);
    if (next !== "isolate" && selected !== ASSEMBLY) onSelect(ASSEMBLY);
  };
  const zh = lang === "zh";
  const isolateLabel = zh ? "隔离选中零件" : "Isolate selected part";
  const allLabel = zh ? "返回整体" : "Show full assembly";
  const playLabel = playing ? (zh ? "暂停" : "Pause") : (zh ? "播放装配" : "Play assembly");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector('[aria-modal="true"]') && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)) {
        setPlaying(false);
        setView("all");
        onSelect(ASSEMBLY);
      }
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
          camera={{ position: preview ? [0.26, 0.16, 0.32] : [0.13, 0.1, 0.16], fov: 32, near: 0.001, far: 20 }}
          gl={{ antialias: true, preserveDrawingBuffer: true }}
          onCreated={({ gl }) => {
            gl.localClippingEnabled = true;
            gl.toneMapping = THREE.ACESFilmicToneMapping;
            gl.toneMappingExposure = 1.05;
          }}
        >
          <hemisphereLight args={[palette.sky, palette.ground, palette.light]} />
          <ViewInset left={insets.left} right={insets.right} />
          <directionalLight position={[3, 5, 2]} intensity={2.2} />
          <directionalLight position={[-4, 2, -3]} intensity={0.8} />
          <Suspense fallback={null}>
            <ModelBoundary key={`${preview && !failedUrl ? "preview" : glbUrl}:${attempt}`} onError={() => setFailedUrl(glbUrl)}>
              <Bounds margin={1.3} maxDuration={reduced || preview ? 0.001 : 0.5}>
                <Model
                  url={glbUrl}
                  preview={preview}
                  instanceIds={instanceIds}
                  selected={selected}
                  hovered={hovered}
                  onSelect={onSelect}
                  onHover={onHover}
                  fitRef={fitRef}
                  isolated={isolated}
                  reveal={reduced ? null : reveal}
                  visibleIds={visibleIds}
                  edgeColor={palette.edge}
                  selectColor={palette.select}
                  hoverColor={palette.hover}
                  onLoaded={(url, box) => {
                    setLoadedUrl(url);
                    setFloorY(box.min.y - 0.0005);
                    const size = box.getSize(new THREE.Vector3()).length();
                    setGridScale(size > 1 ? 0.1 : size > 0.3 ? 0.05 : 0.01);
                  }}
                />
              </Bounds>
            </ModelBoundary>
          </Suspense>
          <Grid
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
          />
          <OrbitControls makeDefault enableDamping={!reduced} dampingFactor={0.12} />
        </Canvas>
      )}

      {state === "sketch" && <div className="viewer-sketch">{sketch}</div>}

      {state === "loading" && !(preview && loadedUrl) && (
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

      {drawingUrl && (
        <div className="viewer-mode" role="tablist" aria-label={t.viewMode}>
          <button type="button" role="tab" aria-selected={!drawing} className={!drawing ? "on" : ""} onClick={() => setMode("3d")}>
            <Box size={13} aria-hidden /> {t.model3d}
          </button>
          <button type="button" role="tab" aria-selected={!!drawing} className={drawing ? "on" : ""} onClick={() => setMode("2d")}>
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
        <button type="button" className="icon-btn" onClick={() => fitRef.current?.()} disabled={state !== "ready"} title={t.fit} aria-label={t.fit}>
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
      {enabled && layers && (
        <div className="viewer-tools viewer-layers" role="group" aria-label={zh ? "装配视图" : "Assembly view"}>
          <button type="button" className="icon-btn" title={isolateLabel} aria-label={isolateLabel} disabled={!canIsolate}
            aria-pressed={!!isolated} onClick={() => show(isolated ? "all" : "isolate")}>
            <Focus size={16} />
          </button>
          {isolated && !reduced && <button type="button" className="icon-btn" title={zh ? "重播分层预览" : "Replay section reveal"} onClick={() => setReveal(n => n + 1)}>
            <RotateCcw size={15} />
          </button>}
          <button type="button" className="icon-btn" title={zh ? "上一步" : "Previous step"} disabled={step <= 1} onClick={() => show(step - 1)}>
            <StepBack size={15} />
          </button>
          <button type="button" className="icon-btn" title={playLabel} aria-label={playLabel} disabled={count < 2}
            onClick={() => playing ? setPlaying(false) : show(step && step < count ? step : 1, true)}>
            {playing ? <Pause size={16} /> : <Play size={16} />}
          </button>
          <button type="button" className="icon-btn" title={zh ? "下一步" : "Next step"} disabled={step >= count} onClick={() => show(step + 1)}>
            <StepForward size={15} />
          </button>
          <span role="status" title={layers[step - 1]?.name}>
            {step ? `${step}/${count} · ${layers[step - 1]?.name}` : isolated ? (zh ? "已隔离" : "Isolated") : (zh ? "整体" : "Full assembly")}
          </span>
          <button type="button" className="icon-btn" title={allLabel} aria-label={allLabel} disabled={view === "all"} onClick={() => show("all")}>
            <Boxes size={16} />
          </button>
        </div>
      )}
      {state === "ready" && bboxMm && (
        <div className="viewer-legend mono num">
          {t.bbox} {bboxMm.map((v) => (Number.isInteger(v) ? v : v.toFixed(1))).join(" × ")} mm
        </div>
      )}
    </div>
  );
}
