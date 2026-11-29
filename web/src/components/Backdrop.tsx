// Full-screen backdrop: a violet halftone sky with a glowing horizon and an aqueduct
// silhouette, drawn in CSS and SVG so it scales without a bitmap.

const W = 1600;
const H = 900;
const GROUND = 872;

function aqueductPath(): string {
  const x0 = 470;
  const x1 = W + 40;
  const deck = (x: number) => 792 - 136 * ((x - x0) / (x1 - x0));
  const parts = [`M${x0},${deck(x0) + 2}L${x1},${deck(x1)}L${x1},${H}L${x0},${H}Z`];
  const n = 17;
  const at = (u: number) => x0 + (x1 - x0) * u ** 1.55;
  for (let i = 0; i < n; i++) {
    const a = at(i / n);
    const b = at((i + 1) / n);
    const bay = b - a;
    const pier = bay * 0.3;
    const left = a + pier / 2;
    const right = b - pier / 2;
    const r = (right - left) / 2;
    const crown = deck((a + b) / 2) + 10 + bay * 0.42;
    const spring = crown + r;
    parts.push(`M${left},${GROUND}V${spring}A${r},${r} 0 0 1 ${right},${spring}V${GROUND}Z`);
  }
  return parts.join("");
}

const AQUEDUCT = aqueductPath();
const HILLS = `M0,${GROUND - 92}C160,${GROUND - 128} 300,${GROUND - 96} 420,${GROUND - 112}S700,${GROUND - 140} 880,${GROUND - 104}S1240,${GROUND - 92} ${W},${GROUND - 118}V${H}H0Z`;
const CYPRESS = [
  [26, 118, 13],
  [58, 152, 15],
  [96, 104, 12],
];

export function Backdrop() {
  return (
    <div className="ambient" aria-hidden>
      <div className="bd-sky" />
      <svg className="bd-scene" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMax slice">
        <path className="bd-far" d={HILLS} />
        <rect className="bd-near" x="0" y={GROUND - 4} width={W} height={H - GROUND + 4} />
        <path className="bd-near" d={AQUEDUCT} fillRule="evenodd" />
        {CYPRESS.map(([x, h, w]) => (
          <ellipse key={x} className="bd-near" cx={x} cy={GROUND - h / 2 + 6} rx={w} ry={h / 2} />
        ))}
      </svg>
      <div className="bd-dots" />
    </div>
  );
}
