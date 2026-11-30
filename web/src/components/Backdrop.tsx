import { useEffect, useRef } from "react";

// Full-screen backdrop: each theme's engraving or woodblock print (public domain, see
// public/backdrops/README.md) redrawn as fine ASCII art on a monospace grid over the sky gradient.
// The picture slowly pushes in and drifts, the characters shimmer, and the pointer lights up
// the art around it.

interface Art {
  src: string;
  // "dark": characters are darker than the ground, so dark areas of the print get dense glyphs.
  // "light": characters are lighter than the ground, so bright areas get dense glyphs.
  ink: "dark" | "light";
  gamma: number;
  // Share of the picture that stays blank: the paper of an engraving, the sky of a print.
  blank: number;
  // Where the picture stays anchored while it pans and zooms (0..1 of the image).
  focus: [number, number];
}

const base = import.meta.env.BASE_URL;
const ART: Record<string, Art> = {
  paper: { src: "backdrops/paper.webp", blank: 0.45, ink: "dark", gamma: 1.15, focus: [0.42, 0.55] },
  greige: { src: "backdrops/greige.webp", blank: 0.4, ink: "dark", gamma: 1.1, focus: [0.5, 0.5] },
  graphite: { src: "backdrops/graphite.webp", blank: 0.45, ink: "light", gamma: 1.25, focus: [0.55, 0.5] },
  cobalt: { src: "backdrops/cobalt.webp", blank: 0.4, ink: "light", gamma: 1.3, focus: [0.4, 0.5] },
  coral: { src: "backdrops/coral.webp", blank: 0.45, ink: "dark", gamma: 1.2, focus: [0.62, 0.45] },
  night: { src: "backdrops/night.webp", blank: 0.5, ink: "light", gamma: 1.05, focus: [0.5, 0.5] },
};

// Sparse to dense.
const RAMP = " .,:;i1tfLCG08@";
const FONT_PX = 9;
const LINE_PX = 10;
const LIT_RADIUS = 190;
const TIERS = 8;

const fract = (v: number) => v - Math.floor(v);
const hash = (a: number, b: number, s = 0) => fract(Math.sin(a * 12.9898 + b * 78.233 + s * 37.719) * 43758.5453);

interface Luma {
  w: number;
  h: number;
  img: HTMLImageElement;
  pct: (q: number) => number;
}

const cache = new Map<string, Promise<Luma>>();
function loadLuma(src: string): Promise<Luma> {
  let p = cache.get(src);
  if (!p) {
    p = new Promise<Luma>((resolve, reject) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        const c = document.createElement("canvas");
        c.width = img.naturalWidth;
        c.height = img.naturalHeight;
        const ctx = c.getContext("2d", { willReadFrequently: true })!;
        ctx.drawImage(img, 0, 0);
        const px = ctx.getImageData(0, 0, c.width, c.height).data;
        const data = new Float32Array(c.width * c.height);
        for (let i = 0; i < data.length; i++) data[i] = px[i * 4] / 255;
        const sorted = Float32Array.from(data).sort();
        const pct = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
        resolve({ w: c.width, h: c.height, img, pct });
      };
      img.onerror = reject;
      img.src = base + src;
    });
    cache.set(src, p);
  }
  return p;
}

export function Backdrop() {
  const root = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const el = root.current;
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!el || !canvas || !ctx) return;
    const html = document.documentElement;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");

    let art: Art = ART.paper;
    let luma: Luma | null = null;
    let ink = "";
    let lit = "";
    let W = 0;
    let H = 0;
    let cw = 5.4;
    let cols = 0;
    let rows = 0;
    const pointer = { x: -1e4, y: -1e4, on: false };
    let disposed = false;

    const readTheme = () => {
      const cs = getComputedStyle(html);
      ink = cs.getPropertyValue("--ascii-ink").trim() || "#000";
      lit = cs.getPropertyValue("--bd-lit").trim() || ink;
      art = ART[html.dataset.theme ?? ""] ?? ART.paper;
      luma = null;
      loadLuma(art.src).then(
        (l) => {
          if (disposed || ART[html.dataset.theme ?? ""] !== art) return;
          luma = l;
          if (still.matches) draw(0);
        },
        () => {},
      );
      const mono = cs.getPropertyValue("--mono").trim() || "monospace";
      ctx.font = `${FONT_PX}px ${mono}`;
    };
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = window.innerWidth;
      H = window.innerHeight;
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const mono = getComputedStyle(html).getPropertyValue("--mono").trim() || "monospace";
      ctx.font = `${FONT_PX}px ${mono}`;
      ctx.textBaseline = "top";
      cw = ctx.measureText("M").width || 5.4;
      cols = Math.ceil(W / cw);
      rows = Math.ceil(H / LINE_PX);
    };

    const tiers = Array.from({ length: TIERS * 2 }, () => [] as string[]);
    // The print is resampled to one pixel per character cell, so each glyph stands for the
    // average tone under it rather than one pixel of hatching.
    const sampler = document.createElement("canvas");
    const sctx = sampler.getContext("2d", { willReadFrequently: true })!;
    const draw = (t: number) => {
      ctx.clearRect(0, 0, W, H);
      const l = luma;
      if (!l) return;
      // Cover the viewport, then push in slowly and drift around the focus point.
      const zoom = 1.03 + 0.05 * (0.5 - 0.5 * Math.cos(t / 22));
      const s = Math.max(W / l.w, H / l.h) * zoom;
      const [fx, fy] = art.focus;
      const ox = W / 2 - fx * l.w * s + Math.sin(t / 31) * W * 0.02;
      const oy = H / 2 - fy * l.h * s + Math.sin(t / 43) * H * 0.012;
      const frame = Math.floor(t * 3);
      const n = RAMP.length - 1;
      const dark = art.ink === "dark";
      // Levels: everything lighter (or darker, for light ink) than the blank share maps to 0.
      const lo = dark ? 1 - l.pct(1 - art.blank) : l.pct(art.blank);
      const hi = dark ? 1 - l.pct(0.01) : l.pct(0.99);
      const span = Math.max(hi - lo, 0.05);
      if (sampler.width !== cols || sampler.height !== rows) {
        sampler.width = cols;
        sampler.height = rows;
      }
      sctx.imageSmoothingEnabled = true;
      sctx.imageSmoothingQuality = "high";
      sctx.fillStyle = dark ? "#fff" : "#000";
      sctx.fillRect(0, 0, cols, rows);
      sctx.drawImage(l.img, ox / cw, oy / LINE_PX, (l.w * s) / cw, (l.h * s) / LINE_PX);
      const px = sctx.getImageData(0, 0, cols, rows).data;

      for (let r = 0; r < rows; r++) {
        for (const tier of tiers) {
          tier.length = cols;
          tier.fill(" ");
        }
        const y = (r + 0.5) * LINE_PX;
        for (let c = 0; c < cols; c++) {
          const x = (c + 0.5) * cw;
          let v = px[(r * cols + c) * 4] / 255;
          v = dark ? 1 - v : v;
          v = (v - lo) / span;
          if (v <= 0.04) v = 0;
          else {
            v = Math.min(1, v) ** art.gamma;
            // A slow shimmer: each drawn cell's level wobbles a little from frame to frame.
            v += (hash(c, r, frame + Math.floor(hash(r, c) * 7)) - 0.5) * 0.05;
          }
          let lift = 0;
          if (pointer.on) {
            const d = Math.hypot(x - pointer.x, y - pointer.y);
            if (d < LIT_RADIUS) lift = (1 - d / LIT_RADIUS) ** 1.5;
          }
          v = Math.min(1, Math.max(0, v + (v > 0 ? lift * 0.25 : lift * hash(c, r, 5) * 0.12)));
          const k = Math.round(v * n);
          if (k <= 0) continue;
          const tier = Math.min(TIERS - 1, Math.floor(v * TIERS));
          tiers[(lift > 0.08 ? TIERS : 0) + tier][c] = RAMP[k];
        }
        const ty = r * LINE_PX;
        for (let i = 0; i < tiers.length; i++) {
          const line = tiers[i].join("");
          if (!line.trim()) continue;
          const litTier = i >= TIERS;
          ctx.fillStyle = litTier ? lit : ink;
          // Tone lives in both the glyph and its opacity, so light areas stay quiet.
          ctx.globalAlpha = (((i % TIERS) + 1) / TIERS) ** 1.3;
          ctx.fillText(line, 0, ty);
        }
      }
      ctx.globalAlpha = 1;
    };

    readTheme();
    resize();
    const start = performance.now();
    let last = 0;
    let raf = 0;
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      if (now - last < 66 || document.hidden) return;
      last = now;
      draw((now - start) / 1000);
    };
    const run = () => {
      cancelAnimationFrame(raf);
      if (still.matches) draw(0);
      else raf = requestAnimationFrame(tick);
    };
    run();
    still.addEventListener("change", run);

    const onResize = () => {
      resize();
      if (still.matches) draw(0);
    };
    window.addEventListener("resize", onResize);
    const themeWatch = new MutationObserver(() => {
      readTheme();
      resize();
    });
    themeWatch.observe(html, { attributes: true, attributeFilter: ["data-theme"] });
    document.fonts?.ready.then(onResize);

    const onMove = (e: PointerEvent) => {
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      pointer.on = true;
      el.style.setProperty("--mx", `${e.clientX}px`);
      el.style.setProperty("--my", `${e.clientY}px`);
      el.classList.add("is-lit");
      if (still.matches) draw(0);
    };
    const onLeave = () => {
      pointer.on = false;
      el.classList.remove("is-lit");
      if (still.matches) draw(0);
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    html.addEventListener("pointerleave", onLeave);
    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      still.removeEventListener("change", run);
      window.removeEventListener("resize", onResize);
      themeWatch.disconnect();
      window.removeEventListener("pointermove", onMove);
      html.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  return (
    <div className="ambient" ref={root} aria-hidden>
      <div className="bd-sky" />
      <div className="bd-light" />
      <canvas className="bd-ascii" ref={canvasRef} />
    </div>
  );
}
