import type { DesignSpec } from "@contract/api";
import { usePrefs } from "../prefs";

const C = Math.cos(Math.PI / 6);
const S = Math.sin(Math.PI / 6);

function numParam(design: DesignSpec | null, partId: string | undefined, name: string) {
  const v = design?.parts.find((p) => p.id === partId)?.params.find((p) => p.name === name)?.value;
  return typeof v === "number" ? v : null;
}

// Isometric pre-build sketch of a block-family part, drawn from its current parameters.
export function Sketch({ design }: { design: DesignSpec | null }) {
  const { t } = usePrefs();
  const block = design?.parts.find((p) => p.family === "block" || p.family === "plate");
  const L = numParam(design, block?.id, "length_mm");
  const W = numParam(design, block?.id, "width_mm");
  const H = numParam(design, block?.id, "height_mm");
  const edge = numParam(design, block?.id, "edge_distance_mm");
  const cbore = numParam(design, block?.id, "cbore_diameter_mm") ?? 11;
  const known = L !== null && W !== null && H !== null;
  const [l, w, h] = known ? [L, W, H] : [80, 80, 50];

  const VW = 420;
  const VH = 280;
  const rawW = (l + w) * C;
  const rawH = (l + w) * S + h;
  const k = Math.min((VW - 120) / rawW, (VH - 90) / rawH);
  const ox = VW / 2 - ((l - w) * C * k) / 2;
  const oy = (VH - rawH * k) / 2 + h * k;
  const P = (x: number, y: number, z: number) => [ox + (x - z) * C * k, oy + ((x + z) * S - y) * k] as const;
  const pts = (...p: (readonly [number, number])[]) => p.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

  const top = pts(P(0, h, 0), P(l, h, 0), P(l, h, w), P(0, h, w));
  const right = pts(P(l, h, 0), P(l, 0, 0), P(l, 0, w), P(l, h, w));
  const front = pts(P(0, h, w), P(l, h, w), P(l, 0, w), P(0, 0, w));
  const holes =
    known && edge !== null
      ? [
          [edge, edge],
          [l - edge, edge],
          [l - edge, w - edge],
          [edge, w - edge],
        ]
      : [];
  const r = cbore / 2;
  const center = P(l / 2, h, w / 2);
  const lMid = P(l / 2, 0, w);
  const wMid = P(l, 0, w / 2);
  const hMid = P(0, h / 2, w);

  return (
    <figure className="sketch">
      <svg viewBox={`0 0 ${VW} ${VH}`} role="img" aria-label={known ? `${l} × ${w} × ${h} mm` : t.sketchWaiting}>
        <g className={known ? "sk-solid" : "sk-ghost"}>
          <polygon points={right} className="sk-face sk-right" />
          <polygon points={front} className="sk-face sk-front" />
          <polygon points={top} className="sk-face sk-top" />
        </g>
        {holes.map(([x, z], i) => {
          const [cx, cy] = P(x, h, z);
          return (
            <g key={i} className="sk-hole">
              <ellipse cx={cx} cy={cy} rx={Math.SQRT2 * r * C * k} ry={Math.SQRT2 * r * S * k} />
              <ellipse cx={cx} cy={cy} rx={Math.SQRT2 * r * 0.6 * C * k} ry={Math.SQRT2 * r * 0.6 * S * k} className="sk-hole-in" />
            </g>
          );
        })}
        {known && edge === null && (
          <g className="sk-pending">
            {[
              [0.14, 0.14],
              [0.86, 0.14],
              [0.86, 0.86],
              [0.14, 0.86],
            ].map(([fx, fz], i) => {
              const [cx, cy] = P(l * fx, h, w * fz);
              return <ellipse key={i} cx={cx} cy={cy} rx={Math.SQRT2 * r * C * k} ry={Math.SQRT2 * r * S * k} />;
            })}
            <text x={center[0]} y={center[1] + 4} textAnchor="middle">
              {t.sketchPending}
            </text>
          </g>
        )}
        {known ? (
          <g className="sk-dims num">
            <text x={lMid[0] - 18} y={lMid[1] + 22} textAnchor="end">
              {l}
            </text>
            <text x={wMid[0] + 16} y={wMid[1] + 20} textAnchor="start">
              {w}
            </text>
            <text x={hMid[0] - 12} y={hMid[1] + 4} textAnchor="end">
              {h}
            </text>
          </g>
        ) : (
          <text x={VW / 2} y={VH - 14} textAnchor="middle" className="sk-caption">
            {t.sketchWaiting}
          </text>
        )}
      </svg>
      <figcaption>{known ? `${l} × ${w} × ${h} mm · ${t.sketchHint}` : t.sketchHint}</figcaption>
    </figure>
  );
}
