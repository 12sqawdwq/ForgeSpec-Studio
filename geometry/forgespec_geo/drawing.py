"""2D drawing sheet: hidden-line projections of the built assembly as one SVG.

Three orthographic views in first-angle projection (GB/T 14692: front, top below it, left view
to its right) share one scale; an isometric view, a parts list and a title block fill the rest.
Overall dimensions come from the assembly's bounding box.
"""

from __future__ import annotations

from datetime import date
from html import escape
from typing import Any

from build123d import Compound, GeomType, Vector

W, H = 420.0, 297.0  # A3 landscape, mm
MARGIN = 10.0
INK, HIDDEN, DIM, PAPER = "#1c1530", "#8a83a6", "#7c4dff", "#fbfaff"
FONT = "'Noto Sans CJK SC','Noto Sans SC','PingFang SC',sans-serif"

# name, viewport direction (from the centre towards the eye), up
VIEWS = {
    "front": ("主视图", (0, -1, 0), (0, 0, 1)),
    "top": ("俯视图", (0, 0, 1), (0, 1, 0)),
    "left": ("左视图", (-1, 0, 0), (0, 0, 1)),
    "iso": ("等轴测图", (1, -1, 0.8), (0, 0, 1)),
}


def _polylines(edges) -> list[list[tuple[float, float]]]:
    out = []
    for e in edges:
        try:
            if e.geom_type == GeomType.LINE:
                # PolyAlgo emits many short thread segments. Their parameter
                # endpoints need no arc-length inversion.
                curve = e.geom_adaptor()
                a, b = curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter())
                out.append([(a.X(), a.Y()), (b.X(), b.Y())])
                continue
            n = max(8, min(48, int(e.length / 2)))
            pts = [e.position_at(i / (n - 1)) for i in range(n)]
        except Exception:  # noqa: BLE001 - fallback, disclosed: HLR can emit degenerate (near zero-length) edges that OCCT cannot sample; they draw nothing, so skip them
            continue
        out.append([(p.X, p.Y) for p in pts])
    return out


def _project(shape, direction, up, center: Vector, dist: float):
    """Hidden-line removal on the mesh (HLRBRep_PolyAlgo). build123d's project_to_viewport uses the
    exact HLRBRep_Algo, which takes ~10 s per view on an 11-body engine; the mesh version is
    near-instant and its chords are invisible at drawing scale. Smooth (tangent) edges are omitted,
    as drawings usually do."""
    from OCP.BRepLib import BRepLib
    from OCP.gp import gp_Ax1, gp_Ax2
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_PolyAlgo, HLRBRep_PolyHLRToShape

    d = Vector(*direction).normalized()
    ax = gp_Ax2()
    ax.SetAxis(gp_Ax1((center + d * dist).to_pnt(), d.to_dir()))
    ax.SetYDirection(Vector(*up).normalized().to_dir())
    algo = HLRBRep_PolyAlgo()
    algo.Load(shape.wrapped)
    projector = HLRAlgo_Projector(ax)  # keep a Python reference; a temporary is freed before Update
    algo.Projector(projector)
    algo.Update()
    hlr = HLRBRep_PolyHLRToShape()
    hlr.Update(algo)

    def lines(*compounds):
        out = []
        for c in compounds:
            if not c.IsNull():
                edges = Compound(c).edges()
                for e in edges:
                    BRepLib.BuildCurves3d_s(e.wrapped, 1e-4)  # HLR edges carry only 2D curves
                out += _polylines(edges)
        return out

    return lines(hlr.VCompound(), hlr.OutLineVCompound()), lines(hlr.HCompound(), hlr.OutLineHCompound())


def _extent(lines) -> tuple[float, float, float, float]:
    xs = [x for ln in lines for x, _ in ln] or [0.0]
    ys = [y for ln in lines for _, y in ln] or [0.0]
    return min(xs), min(ys), max(xs), max(ys)


def _path(lines, tf, **attrs) -> str:
    d = " ".join("M" + " L".join(f"{a:.2f},{b:.2f}" for a, b in map(tf, ln)) for ln in lines if len(ln) > 1)
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<path d="{d}" fill="none" {extra}/>' if d else ""


def _text(x, y, s, size=3.5, anchor="middle", color=INK, weight=400) -> str:
    return f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="{anchor}" fill="{color}" font-weight="{weight}" font-family="{FONT}">{escape(str(s))}</text>'


def _fmt(v: float) -> str:
    return f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}"


def _dim_h(x0, x1, y, value, above=True) -> str:
    """Horizontal dimension line with arrows; y is the line position on the sheet."""
    a, ty = 1.6, y - 1.2 if above else y + 4.0
    return (
        f'<line x1="{x0:.2f}" y1="{y:.2f}" x2="{x1:.2f}" y2="{y:.2f}" stroke="{DIM}" stroke-width="0.25"/>'
        f'<path d="M{x0:.2f},{y:.2f} l{a},-0.6 v1.2 z M{x1:.2f},{y:.2f} l-{a},-0.6 v1.2 z" fill="{DIM}"/>'
        + _text((x0 + x1) / 2, ty, _fmt(value), 3.2, color=DIM)
    )


def _dim_v(x, y0, y1, value) -> str:
    a = 1.6
    cx, cy = x - 1.2, (y0 + y1) / 2
    return (
        f'<line x1="{x:.2f}" y1="{y0:.2f}" x2="{x:.2f}" y2="{y1:.2f}" stroke="{DIM}" stroke-width="0.25"/>'
        f'<path d="M{x:.2f},{y0:.2f} l-0.6,{a} h1.2 z M{x:.2f},{y1:.2f} l-0.6,-{a} h1.2 z" fill="{DIM}"/>'
        f'<text x="{cx:.2f}" y="{cy:.2f}" font-size="3.2" text-anchor="middle" fill="{DIM}" font-family="{FONT}" transform="rotate(-90 {cx:.2f} {cy:.2f})">{_fmt(value)}</text>'
    )


def _ext(x0, y0, x1, y1) -> str:
    return f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{DIM}" stroke-width="0.18" stroke-dasharray="0"/>'


NICE_SCALES = [10, 5, 4, 2.5, 2, 1.5, 1, 1 / 1.5, 1 / 2, 1 / 2.5, 1 / 4, 1 / 5, 1 / 10, 1 / 15, 1 / 20, 1 / 25, 1 / 50, 1 / 100]


def _scale_label(s: float) -> str:
    return f"{_fmt(s)}:1" if s >= 1 else f"1:{_fmt(1 / s)}"


def drawing_svg(job, title: str | None = None) -> str:
    from OCP.BRepMesh import BRepMesh_IncrementalMesh

    shape = Compound(children=[p.shape for p in job.placed])
    bb = shape.bounding_box()  # before meshing: calling it after the mesh leaves PolyAlgo with no edges
    BRepMesh_IncrementalMesh(shape.wrapped, 0.05, False, 0.3, True)
    center, dist = bb.center(), 4 * max(bb.size.X, bb.size.Y, bb.size.Z, 1.0)
    proj = {k: _project(shape, d, up, center, dist) for k, (_, d, up) in VIEWS.items()}
    ext = {k: _extent(v + h) for k, (v, h) in proj.items()}
    size = {k: (e[2] - e[0], e[3] - e[1]) for k, e in ext.items()}

    # Sheet zones: orthographic block on the left 62 %, isometric + tables on the right.
    left_w, top_h = 0.62 * (W - 2 * MARGIN), H - 2 * MARGIN
    fw, fh = size["front"]
    tw, th = size["top"]
    lw, lh = size["left"]
    gap = 22.0  # room for dimensions between views, in sheet mm
    fit_w = (left_w - 3 * gap) / max(fw + lw, 1e-6)
    fit_h = (top_h - 3 * gap) / max(fh + th, 1e-6)
    scale = next((s for s in NICE_SCALES if s <= min(fit_w, fit_h)), NICE_SCALES[-1])

    block_w, block_h = (fw + lw) * scale + gap, (fh + th) * scale + gap
    ox = MARGIN + (left_w - block_w) / 2 + 6
    oy = MARGIN + (top_h - block_h) / 2 + 4
    # sheet origin (top-left) of each orthographic view's box
    pos = {"front": (ox, oy), "left": (ox + fw * scale + gap, oy), "top": (ox, oy + fh * scale + gap)}

    def tf_for(key, s, x0, y0):
        e = ext[key]
        return lambda p: (x0 + (p[0] - e[0]) * s, y0 + (e[3] - p[1]) * s)

    body: list[str] = []
    for key in ("front", "top", "left"):
        tf = tf_for(key, scale, *pos[key])
        vis, hid = proj[key]
        body.append(_path(hid, tf, stroke=HIDDEN, stroke_width=0.18, stroke_dasharray="1.2,0.8"))
        body.append(_path(vis, tf, stroke=INK, stroke_width=0.35, stroke_linecap="round"))
        x0, y0 = pos[key]
        w, h = size[key][0] * scale, size[key][1] * scale
        body.append(_text(x0 + w / 2, y0 - 12 if key != "top" else y0 + h + 9, VIEWS[key][0], 4, weight=700))
        if key == "front":
            body += [_ext(x0, y0, x0, y0 - 7), _ext(x0 + w, y0, x0 + w, y0 - 7), _dim_h(x0, x0 + w, y0 - 5, bb.size.X)]
            body += [_ext(x0, y0, x0 - 7, y0), _ext(x0, y0 + h, x0 - 7, y0 + h), _dim_v(x0 - 5, y0, y0 + h, bb.size.Z)]
        if key == "top":
            body += [_ext(x0, y0, x0 - 7, y0), _ext(x0, y0 + h, x0 - 7, y0 + h), _dim_v(x0 - 5, y0, y0 + h, bb.size.Y)]
    # projection link lines between front/top/left are implied by alignment; draw a light axis cross
    fx, fy = pos["front"]
    body.append(f'<line x1="{fx - 4:.2f}" y1="{fy + fh * scale + gap / 2:.2f}" x2="{fx + (fw + lw) * scale + gap + 4:.2f}" y2="{fy + fh * scale + gap / 2:.2f}" stroke="{HIDDEN}" stroke-width="0.12" stroke-dasharray="6,1,1,1"/>')

    # Isometric view, fitted into the right column above the tables.
    rx0, rx1 = MARGIN + left_w + 6, W - MARGIN - 4
    iw, ih = size["iso"]
    iso_top, iso_bottom = MARGIN + 10, H - MARGIN - 118
    s_iso = min((rx1 - rx0) / max(iw, 1e-6), (iso_bottom - iso_top) / max(ih, 1e-6)) * 0.92
    ix = rx0 + (rx1 - rx0 - iw * s_iso) / 2
    iy = iso_top + (iso_bottom - iso_top - ih * s_iso) / 2
    tf = tf_for("iso", s_iso, ix, iy)
    body.append(_path(proj["iso"][0], tf, stroke=INK, stroke_width=0.3, stroke_linecap="round"))
    body.append(_text((rx0 + rx1) / 2, iso_top - 2, VIEWS["iso"][0], 4, weight=700))

    # Parts list (明细栏) and title block, stacked at the bottom right.
    from .build import bom  # local import: build imports this module

    rows = bom(job.design)
    tx0, tx1 = rx0 - 2, W - MARGIN
    cols = [tx0, tx0 + 10, tx0 + 58, tx0 + 104, tx1]
    title_h, row_h = 26.0, 5.6
    max_rows = int((H - MARGIN - title_h - (iso_bottom + 6)) / row_h) - 1
    shown = rows[:max_rows]
    table_bottom = H - MARGIN - title_h
    table_top = table_bottom - row_h * (len(shown) + 1)
    g = [f'<rect x="{tx0:.2f}" y="{table_top:.2f}" width="{tx1 - tx0:.2f}" height="{H - MARGIN - table_top:.2f}" fill="none" stroke="{INK}" stroke-width="0.5"/>']
    for i in range(len(shown) + 1):
        y = table_bottom - row_h * (i + 1)
        g.append(f'<line x1="{tx0:.2f}" y1="{y:.2f}" x2="{tx1:.2f}" y2="{y:.2f}" stroke="{INK}" stroke-width="0.18"/>')
    for x in cols[1:-1]:
        g.append(f'<line x1="{x:.2f}" y1="{table_top:.2f}" x2="{x:.2f}" y2="{table_bottom:.2f}" stroke="{INK}" stroke-width="0.18"/>')
    head = ["序号", "名称", "规格 / 零件族", "数量"]
    for j, h in enumerate(head):
        g.append(_text((cols[j] + cols[j + 1]) / 2, table_bottom - 1.6, h, 3, weight=700))
    for i, r in enumerate(shown):
        y = table_bottom - row_h * (i + 2) + 4
        spec = r["designation"] if r["kind"] == "standard" else (r.get("family") or "")
        cells = [str(i + 1), r["name"][:14], str(spec)[:16], str(r["qty"])]
        for j, c in enumerate(cells):
            g.append(_text((cols[j] + cols[j + 1]) / 2, y, c, 2.8))
    if len(rows) > len(shown):
        g.append(_text(tx0 + 2, table_top - 1.5, f"另有 {len(rows) - len(shown)} 项见报告", 2.6, "start", HIDDEN))

    # title block
    ty = H - MARGIN - title_h
    name = title or job.design.get("name") or "装配体"
    pcs = sum(r["qty"] for r in rows)
    g.append(f'<line x1="{tx0:.2f}" y1="{ty + 13:.2f}" x2="{tx1:.2f}" y2="{ty + 13:.2f}" stroke="{INK}" stroke-width="0.25"/>')
    g.append(f'<line x1="{tx0 + 70:.2f}" y1="{ty + 13:.2f}" x2="{tx0 + 70:.2f}" y2="{H - MARGIN:.2f}" stroke="{INK}" stroke-width="0.25"/>')
    g.append(_text(tx0 + 3, ty + 9, str(name)[:22], 5, "start", weight=700))
    g.append(_text(tx1 - 3, ty + 9, "ForgeSpec Studio", 3.4, "end", DIM, 700))
    g.append(_text(tx0 + 3, ty + 19, f"比例 {_scale_label(scale)}  ·  单位 mm  ·  第一角画法", 2.9, "start"))
    g.append(_text(tx0 + 3, ty + 24, f"{len(rows)} 种零件 / {pcs} 件  ·  包围盒 {_fmt(bb.size.X)}×{_fmt(bb.size.Y)}×{_fmt(bb.size.Z)}", 2.9, "start"))
    g.append(_text(tx0 + 73, ty + 19, f"图号 FS-{job.job_id[:8].upper()}", 2.9, "start"))
    g.append(_text(tx0 + 73, ty + 24, f"日期 {date.today().isoformat()}", 2.9, "start"))

    frame = (
        f'<rect width="{W}" height="{H}" fill="{PAPER}"/>'
        f'<rect x="{MARGIN / 2}" y="{MARGIN / 2}" width="{W - MARGIN}" height="{H - MARGIN}" fill="none" stroke="{INK}" stroke-width="0.25"/>'
        f'<rect x="{MARGIN}" y="{MARGIN}" width="{W - 2 * MARGIN}" height="{H - 2 * MARGIN}" fill="none" stroke="{INK}" stroke-width="0.6"/>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}mm" height="{H}mm">'
        + frame + "".join(body) + "".join(g) + "</svg>"
    )


__all__ = ["drawing_svg"]
