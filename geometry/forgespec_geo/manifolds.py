"""Valve manifold blocks with an ISO 4401 (GB/T 8099) mounting surface on top, from the stack valve
mounting surface figures of handbook section 21-7 4.3 (page 572, cross-checked against page 486).

Block axes: X along length, Y along width, Z up; z = 0 at the bottom, the mounting surface on the
top face, centred on the bolt rectangle. The figure prints y downward from bolt F1; here
Y = cy - y so the printed top edge is +Y.

Each port is drilled vertically from the face to the channel level and met by a straight channel
drilled from one side face. Routing per size is an engineering layout (ROUTES) chosen so the
channels never cross; channel diameter equals the printed port diameter.
User dimensions: block length, width, height. Engineering assumptions, labelled: channel level at
mid-height unless given, bolt thread depth 2 d (the figures do not print it), minimum wall 2 mm
unless given. Simplified: plain bores for threads, no O-ring counterbores (the figures print none),
optional GB/T 2878.1 side ports modelled as a plain bore of d1 to L2.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
STANDARD, PORTS = "ISO 4401", "GB/T 2878.1"
SIZES = ("03", "05", "05-II")
ROUTES = {"03": {"P": "-Y", "T": "+Y", "A": "-X", "B": "+X"},
          "05": {"P": "+Y", "A": "-Y", "B": "-Y", "T": "-X"},
          "05-II": {"P": "+Y", "A": "-Y", "B": "-Y", "T": "-X", "TB": "+X"}}
DIRS = {"+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}
MIN_WALL = 2.0  # engineering assumption unless the user gives min_wall_mm


def features(v: Values) -> list[dict] | None:
    rows = [r for r in library.rows(STANDARD) if r["size"] == str(v.get("size")) and r.get("status") != "unverified"]
    return rows or None


def _thread(t: str) -> tuple[float, float]:
    from . import standards as S

    th = S.thread(t)
    return th["d"], th["pitch"]


def layout(v: Values) -> dict:
    rows = features(v)
    bolts = [r for r in rows if r["kind"] == "bolt"]
    cx = (min(b["x"] for b in bolts) + max(b["x"] for b in bolts)) / 2
    cy = (min(b["y"] for b in bolts) + max(b["y"] for b in bolts)) / 2
    L, W, H = (float(v[k]) for k in ("length_mm", "width_mm", "height_mm"))
    d, pitch = _thread(bolts[0]["d"])
    zc = float(v.get("channel_depth_mm") or H / 2)
    ports = [{"name": r["feature"], "X": r["x"] - cx, "Y": cy - r["y"], "d": float(r["d"]), "exit": ROUTES[v["size"]][r["feature"]]}
             for r in rows if r["kind"] == "port"]
    return {"L": L, "W": W, "H": H, "zc": H - zc, "depth": zc, "ports": ports, "bolt": bolts[0]["d"], "bolt_d": d,
            "tap_r": (d - pitch) / 2, "tap_depth": 2 * d,
            "bolts": [(b["x"] - cx, cy - b["y"]) for b in bolts], "side": library.get(PORTS, v["side_port"]) if v.get("side_port") else None,
            "wall": float(v.get("min_wall_mm") or MIN_WALL)}


def _exit_point(lay: dict, p: dict) -> tuple[float, float, float]:
    dx, dy, _ = DIRS[p["exit"]]
    x = lay["L"] / 2 * dx if dx else p["X"]
    y = lay["W"] / 2 * dy if dy else p["Y"]
    return x, y, lay["zc"]


def segments(lay: dict) -> list[tuple[str, tuple, tuple, float, set]]:
    """(owner, start, end, radius, faces it opens on) for every drilling."""
    out = []
    for p in lay["ports"]:
        r = p["d"] / 2
        out.append((p["name"], (p["X"], p["Y"], lay["H"]), (p["X"], p["Y"], lay["zc"]), r, {"+Z"}))
        e = _exit_point(lay, p)
        out.append((p["name"], e, (p["X"], p["Y"], lay["zc"]), r, {p["exit"]}))
        if lay["side"]:
            s = lay["side"]
            dx, dy, _ = DIRS[p["exit"]]
            inner = (e[0] - dx * s["L2"], e[1] - dy * s["L2"], e[2])
            out.append((p["name"], e, inner, s["d1"] / 2, {p["exit"]}))
    for i, (x, y) in enumerate(lay["bolts"]):
        out.append((f"F{i + 1}", (x, y, lay["H"]), (x, y, lay["H"] - lay["tap_depth"]), lay["tap_r"], {"+Z"}))
    return out


def _seg_dist(p1, q1, p2, q2) -> float:
    """Shortest distance between two 3D segments (Ericson, Real-Time Collision Detection 5.1.9)."""
    sub = lambda a, b: [a[i] - b[i] for i in range(3)]  # noqa: E731
    dot = lambda a, b: sum(a[i] * b[i] for i in range(3))  # noqa: E731
    d1, d2, r = sub(q1, p1), sub(q2, p2), sub(p1, p2)
    a, e, f = dot(d1, d1), dot(d2, d2), dot(d2, r)
    c, b = dot(d1, r), dot(d1, d2)
    denom = a * e - b * b
    s = min(max((b * f - c * e) / denom, 0), 1) if denom > 1e-12 else 0.0
    t = (b * s + f) / e
    if t < 0:
        t, s = 0.0, min(max(-c / a, 0), 1)
    elif t > 1:
        t, s = 1.0, min(max((b - c) / a, 0), 1)
    c1 = [p1[i] + d1[i] * s for i in range(3)]
    c2 = [p2[i] + d2[i] * t for i in range(3)]
    return math.dist(c1, c2)


def walls(lay: dict) -> list[tuple[float, str]]:
    """Wall between every pair of drillings of different owners, and from each drilling to every
    face it does not open on."""
    segs = segments(lay)
    out = []
    for i, (o1, a1, b1, r1, _) in enumerate(segs):
        for o2, a2, b2, r2, _ in segs[i + 1:]:
            if o1 != o2:
                out.append((_seg_dist(a1, b1, a2, b2) - r1 - r2, f"{o1}-{o2}"))
        bounds = {"+X": lay["L"] / 2, "-X": lay["L"] / 2, "+Y": lay["W"] / 2, "-Y": lay["W"] / 2}
        for face in ("+X", "-X", "+Y", "-Y", "-Z", "+Z"):
            if face in segs[i][4]:
                continue
            if face == "-Z":
                gap = min(a1[2], b1[2]) - r1
            elif face == "+Z":
                gap = lay["H"] - max(a1[2], b1[2]) - r1
            else:
                k = 0 if "X" in face else 1
                sign = 1 if face[0] == "+" else -1
                gap = bounds[face] - max(sign * a1[k], sign * b1[k]) - r1
            out.append((gap, f"{o1}-{face}"))
    return out


def conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("size"):
        return []
    if features(v) is None:
        return [("size", "安装面规格不在手册 4.3 节已录入的 03（φ6）、05（φ10 I 型）、05-II（φ10 II 型）中", [(s, s, i == 0) for i, s in enumerate(SIZES)])]
    out = []
    if v.get("side_port") and library.get(PORTS, v["side_port"]) is None:
        out.append(("side_port", "侧面油口螺纹不在 GB/T 2878.1 表 21-6-24 中", [(r["designation"], r["designation"], r["designation"] == "M14x1.5") for r in library.rows(PORTS)][:8]))
        return out
    if any(v.get(k) is None for k in ("length_mm", "width_mm", "height_mm")):
        return out
    lay = layout(v)
    if lay["side"] and lay["side"]["d1"] <= max(p["d"] for p in lay["ports"]):
        out.append(("side_port", f"侧面油口 {v['side_port']} 须大于孔道直径", []))
    if not 0 < lay["depth"] < lay["H"]:
        out.append(("channel_depth_mm", "孔道深度须在块高之内", []))
        return out
    bad = [w for w in walls(lay) if w[0] < lay["wall"] - 1e-9]
    if bad:
        worst = min(bad)
        owner, other = worst[1].split("-", 1)
        face = other if other in ("+X", "-X", "+Y", "-Y", "-Z", "+Z") else None
        # Port-to-port walls are fixed by the face pattern and routing; only the wall limit can change them.
        field = ({"+X": "length_mm", "-X": "length_mm", "+Y": "width_mm", "-Y": "width_mm", "-Z": "height_mm", "+Z": "channel_depth_mm"}[face] if face
                 else "channel_depth_mm" if owner.startswith("F") or other.startswith("F") else "min_wall_mm")
        out.append((field, f"孔道最小壁厚 {worst[0]:.2f} mm（{worst[1]}）小于 {lay['wall']:g} mm，需加大块体或调整孔道深度", []))
    return out


def looked_up(v: Values) -> list[tuple]:
    if features(v) is None:
        return []
    rows = features(v)
    src = f"handbook vol. 5 p572, section 21-7 4.3 (GB/T 8099, ISO 4401), size {v['size']}"
    out = [("mounting_bolt", "安装螺钉", rows[-1]["d"] if rows[-1]["kind"] == "bolt" else next(r["d"] for r in rows if r["kind"] == "bolt"), None, src),
           ("port_diameter_mm", "油口直径", next(r["d"] for r in rows if r["kind"] == "port"), "mm", src),
           ("ports", "油口", ",".join(r["feature"] for r in rows if r["kind"] == "port"), None, src)]
    if all(v.get(k) is not None for k in ("length_mm", "width_mm", "height_mm")):
        lay = layout(v)
        out.append(("min_wall_found_mm", "孔道最小壁厚", round(min(walls(lay))[0], 2), "mm", "computed from the drilled channels"))
    return out


def holes(v: Values):
    from .engine import HoleSet

    lay = layout(v)
    return {"bolt_holes": HoleSet([((x, y, lay["H"]), DOWN) for x, y in lay["bolts"]], lay["tap_depth"], lay["bolt"], "tapped")}


def frames(v: Values):
    from .engine import hole_frames_of

    lay = layout(v)
    out = {"mount": ("plane", [Frame((0, 0, lay["H"]), UP, PX)]), "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)])}
    for p in lay["ports"]:
        out[f"port_{p['name']}"] = ("axis", [Frame((p["X"], p["Y"], lay["H"]), UP, PX)])
        out[f"side_{p['name']}"] = ("axis", [Frame(_exit_point(lay, p), DIRS[p["exit"]], UP)])
    return {**out, **hole_frames_of(holes(v))}


def generate(v: Values):
    from build123d import Align, Box, Cylinder, Pos, Rot
    from .engine import drill

    lay = layout(v)
    body = Box(lay["L"], lay["W"], lay["H"], align=(Align.CENTER, Align.CENTER, Align.MIN))
    for owner, a, b, r, _ in segments(lay):
        if owner.startswith("F"):
            continue  # bolt holes are drilled as the tapped HoleSet below
        length = math.dist(a, b)
        mid = Pos(*[(a[i] + b[i]) / 2 for i in range(3)])
        rot = Rot(0, 0, 0) if abs(a[2] - b[2]) > 1e-9 else Rot(0, 90, 0) if abs(a[0] - b[0]) > 1e-9 else Rot(90, 0, 0)
        # Overrun 0.01 mm past each end so the cut opens cleanly through faces and into the meeting drilling.
        body -= mid * rot * Cylinder(r, length + 0.02)
    return drill(body, holes(v)["bolt_holes"])


def part_checks(v: Values) -> list[tuple[str, bool, str]]:
    lay = layout(v)
    rows = features(v)
    n_ports, n_bolts = sum(r["kind"] == "port" for r in rows), sum(r["kind"] == "bolt" for r in rows)
    out = [("ports_from_standard", n_ports == len(lay["ports"]) and n_bolts == len(lay["bolts"]),
            f"ISO 4401 size {v['size']}: {n_ports} ports Ø{lay['ports'][0]['d']:g} and {n_bolts} x {lay['bolt']} from handbook p572")]
    w, where = min(walls(lay))
    out.append(("channels_min_wall", w >= lay["wall"] - 1e-9, f"minimum wall {w:.2f} mm at {where} (limit {lay['wall']:g} mm)"))
    return out


def specs(P, M):
    return {"valve_manifold": M("Valve manifold block with an ISO 4401 mounting surface (handbook 21-7 4.3)", [
        P("size", "安装面规格", None, "str", required=True, choices=SIZES),
        P("length_mm", "块长 X", required=True), P("width_mm", "块宽 Y", required=True), P("height_mm", "块高 Z", required=True),
        P("channel_depth_mm", "孔道距顶面深度（默认块高一半）"), P("min_wall_mm", "最小壁厚（默认 2）", default=MIN_WALL),
        P("side_port", "侧面油口螺纹 GB/T 2878.1", None, "str")],
        frames, generate, lambda v: (float(v["length_mm"]), float(v["width_mm"]), float(v["height_mm"])),
        "mount (top face with the ISO 4401 surface); bottom; port_P/T/A/B(/TB) axes on the face; side_P/... axes at the channel exits; "
        "bolt_holes (tapped, depth 2d assumption). Channels drilled straight from one side face each (fixed routing per size).",
        holes=holes, hole_names=("bolt_holes",), conflicts=conflicts, looked_up=looked_up)}
