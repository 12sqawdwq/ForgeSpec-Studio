"""Roller chain drives: sprockets and chains from GB/T 1243 (table 14-2-1) with the sprocket dimensions
of table 14-2-11 and the drive rules of table 14-2-2 (GB/T 18150).

Simplified, labelled: the tooth space is the roller seating arc (radius ri max of table 14-2-9,
seating angle 130 - 90/z deg, between the standard's minimum and maximum) continued by straight
flanks tangent to it, not the three-arc flank; the hub (diameter from the flange limit dg) is a
plain cylinder. The chain is rollers and plates (no pins), rollers sitting in the tooth spaces on
the wraps and evenly spaced on the spans.
"""

from __future__ import annotations

import math
from typing import Any

from . import keyways, library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
STD = "GB/T 1243"


def chain(v: Values) -> dict | None:
    return library.get(STD, str(v.get("chain_number") or "").upper())


def _strands(v: Values) -> int:
    return int(v.get("strands") or 1)


def pitch_diameter(p: float, z: int) -> float:
    return p / math.sin(math.pi / z)  # table 14-2-11: d = p / sin(180/z)


def sprocket_dims(v: Values) -> dict:
    c = chain(v)
    if c is None:
        raise ValueError(f"GB/T 1243 has no chain number {v.get('chain_number')}")
    p, d1, z, n = c["p"], c["d1"], int(v["teeth"]), _strands(v)
    d = pitch_diameter(p, z)
    da_max, da_min = d + 1.25 * p - d1, d + (1 - 1.6 / z) * p - d1
    bf1 = (0.93 if p <= 12.7 else 0.95) * c["b1"] if n == 1 else (0.91 if p <= 12.7 else 0.93) * c["b1"]  # table 14-2-12
    pt = c["pt"] or 0.0
    dg = p / math.tan(math.pi / z) - 1.04 * c["h2"] - 0.76  # flange limit: the plates must clear the hub
    return {"c": c, "p": p, "d1": d1, "z": z, "n": n, "d": d, "da": (da_max + da_min) / 2, "da_max": da_max, "da_min": da_min,
            "df": d - d1, "bf1": bf1, "bfn": (n - 1) * pt + bf1, "pt": pt, "dg": dg, "ri": 0.505 * d1 + 0.0693 * d1 ** (1 / 3),
            "alpha": 130 - 90 / z}


def _hub(x: dict, v: Values) -> tuple[float, float]:
    bore = float(v.get("bore_diameter_mm") or 0)
    dh = min(x["dg"] - 2, max(1.8 * bore, 0.5 * x["dg"])) if bore else 0.6 * x["dg"]
    return dh, max(1.2 * x["bfn"], 0.8 * bore, 0.15 * x["d"])


def chain_options(v: Values) -> list[tuple[str, str, bool]]:
    return [(c, c, c == "08A") for c in ("06B", "08A", "08B", "10A", "12A", "16A")]


def sprocket_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("chain_number"):
        return []
    c = chain(v)
    if c is None:
        return [("chain_number", f"GB/T 1243 没有链号 {v['chain_number']}", chain_options(v))]
    if _strands(v) > 1 and not c["pt"]:
        return [("strands", f"{c['designation']} 只有单排链（表 14-2-1 无排距）", [("1", "1", True)])]
    if _strands(v) > 3:
        return [("strands", "GB/T 1243 只列出单、双、三排链", [(s, s, s == "1") for s in ("1", "2", "3")])]
    if v.get("teeth") and int(v["teeth"]) < 9:
        return [("teeth", "链轮齿数太少（不少于 9，小链轮推荐 17 以上，表 14-2-2）", [(s, s, s == "17") for s in ("17", "19", "21")])]
    if v.get("teeth") and v.get("bore_diameter_mm") and float(v["bore_diameter_mm"]) >= sprocket_dims(v)["dg"] - 6:
        return [("bore_diameter_mm", f"轴孔太大：要小于齿侧凸缘直径 dg = {sprocket_dims(v)['dg']:.1f} mm 再留壁厚", [])]
    if v.get("teeth"):
        return keyways.conflicts(v, _hub(sprocket_dims(v), v)[0] / 2)
    return []


def sprocket_looked_up(v: Values) -> list[tuple]:
    if not v.get("teeth") or chain(v) is None or sprocket_conflicts(v):
        return []
    x = sprocket_dims(v)
    rule = f"GB/T 1243 {x['c']['designation']}, table 14-2-11"
    return [("pitch_mm", "节距 p", x["p"], "mm", rule), ("pitch_diameter_mm", "分度圆直径 d", round(x["d"], 3), "mm", f"{rule}: d = p / sin(180°/z)"),
            ("outer_diameter_mm", "齿顶圆直径 da", round(x["da"], 3), "mm", f"{rule}: mean of da max {x['da_max']:.2f} and da min {x['da_min']:.2f}"),
            ("root_diameter_mm", "齿根圆直径 df", round(x["df"], 3), "mm", f"{rule}: df = d - d1"),
            ("tooth_width_mm", "齿宽 bf1", round(x["bf1"], 3), "mm", "table 14-2-12"),
            ("flange_limit_mm", "齿侧凸缘直径上限 dg", round(x["dg"], 2), "mm", f"{rule}: dg < p cot(180°/z) - 1.04 h2 - 0.76"),
            *keyways.looked_up(v)]


def sprocket_frames(v: Values):
    x = sprocket_dims(v)
    _, hl = _hub(x, v)
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),  # mid tooth width: chains and the other sprocket refer to it
        "bore": ("hole", [Frame((0, 0, -x["bfn"] / 2 - hl), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, -x["bfn"] / 2 - hl), DOWN, PX)]),
        "top": ("plane", [Frame((0, 0, x["bfn"] / 2), UP, PX)]),
    }


def _gap(x: dict, ang: float):
    """Tooth space at angle ang (rad) as a polygon: seating arc around the pitch point, straight flanks."""
    from build123d import Polygon

    r = x["d"] / 2
    cx, cy = r * math.cos(ang), r * math.sin(ang)
    half = math.radians(x["alpha"]) / 2
    inward = ang + math.pi
    arc = [(cx + x["ri"] * math.cos(inward + t), cy + x["ri"] * math.sin(inward + t)) for t in [-half + 2 * half * k / 12 for k in range(13)]]
    L = (x["da"] - x["d"]) / 2 + x["d1"] + 2

    def out(pt, t):  # along the tangent at the arc end, away from the centre
        a = inward + t + (math.pi / 2 if t > 0 else -math.pi / 2)
        return (pt[0] + L * math.cos(a), pt[1] + L * math.sin(a))

    return Polygon(out(arc[0], -half), *arc, out(arc[-1], half), align=None)


def sprocket_gen(v: Values):
    from build123d import Align, Circle, Cylinder, Pos, extrude

    x = sprocket_dims(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    profile = Circle(x["da"] / 2)
    for k in range(x["z"]):
        profile -= _gap(x, 2 * math.pi * k / x["z"])
    body = None
    for s in range(x["n"]):
        z0 = -x["bfn"] / 2 + s * x["pt"]
        row = Pos(0, 0, z0) * extrude(profile, x["bf1"])
        body = row if body is None else body + row
    if x["n"] > 1:
        body += Pos(0, 0, -x["bfn"] / 2) * Cylinder(min(x["dg"], x["df"]) / 2, x["bfn"], align=mn)  # core between the rows
    dh, hl = _hub(x, v)
    body += Pos(0, 0, -x["bfn"] / 2 - hl) * Cylinder(dh / 2, hl + x["bf1"] / 2, align=mn)
    bore = float(v.get("bore_diameter_mm") or 0)
    if bore:
        body -= Pos(0, 0, -x["bfn"] / 2 - hl) * Cylinder(bore / 2, hl + x["bfn"], align=mn)
        if keyways.wanted(v):
            body = keyways.cut(body, bore, -x["bfn"] / 2 - hl, hl + x["bfn"])
    return body


def sprocket_bbox(v: Values):
    x = sprocket_dims(v)
    return None, None, x["bfn"] + _hub(x, v)[1]  # the tooth spaces trim the tips below da: only the width is checked


# ---- chain and drive ----------------------------------------------------------------------------

def link_count(p: float, z1: int, z2: int, a: float) -> float:
    """Table 14-2-2: X = (z1 + z2)/2 + 2 a/p + f3 p/a, f3 = ((z2 - z1)/2pi)^2."""
    return (z1 + z2) / 2 + 2 * a / p + ((z2 - z1) / (2 * math.pi)) ** 2 * p / a


def centre_range(p: float, z1: int, z2: int) -> tuple[float, float]:
    """Table 14-2-2: a0 min by ratio, a0 max 80 p."""
    small, big = min(z1, z2), max(z1, z2)
    i = big / small
    return (0.2 * small * (i + 1) * p if i < 4 else 0.33 * small * (i - 1) * p), 80 * p


def roller_path(v: Values) -> list[tuple[float, float]]:
    """Roller centres round the loop in the chain's frame (drive sprocket at the origin, driven one at
    the centre distance towards direction_deg); wrap rollers sit on the sprockets' pitch points."""
    c = chain(v)
    p = c["p"]
    z1, z2, a = int(v["drive_teeth"]), int(v["driven_teeth"]), float(v["centre_distance_mm"])
    phi = math.radians(float(v.get("direction_deg") or 0))
    r1, r2 = pitch_diameter(p, z1) / 2, pitch_diameter(p, z2) / 2
    th = math.pi / 2 + math.asin((r2 - r1) / a)  # normal of the upper tangent
    c2 = (a * math.cos(phi), a * math.sin(phi))
    tau = 2 * math.pi

    def gaps(z, lo, hi):  # pitch-point angles in [lo, hi], increasing
        k0 = math.ceil(lo / (tau / z) - 1e-9)
        out = []
        k = k0
        while k * tau / z <= hi + 1e-9:
            out.append(k * tau / z)
            k += 1
        return out

    # Each wrap takes one tooth space beyond the tangent point: the span then leaves on the outside of
    # the pitch circle, so its first roller clears the next tooth.
    s1, s2 = tau / z1, tau / z2
    w1 = gaps(z1, phi + th - s1 + 1e-6, phi + tau - th + s1 - 1e-6)  # drive wrap, upper end to lower end
    w2 = gaps(z2, phi - th - s2 + 1e-6, phi + th + s2 - 1e-6)  # driven wrap, lower end to upper end
    on1 = [(r1 * math.cos(t), r1 * math.sin(t)) for t in w1]
    on2 = [(c2[0] + r2 * math.cos(t), c2[1] + r2 * math.sin(t)) for t in w2]

    def span(p0, p1):
        dist = math.dist(p0, p1)
        n = max(1, round(dist / p))
        return [(p0[0] + (p1[0] - p0[0]) * k / n, p0[1] + (p1[1] - p0[1]) * k / n) for k in range(1, n)]

    return on1 + span(on1[-1], on2[0]) + on2 + span(on2[-1], on1[0])


def chain_gen(v: Values):
    from build123d import Align, Compound, Cylinder, Location, Pos, SlotCenterToCenter, extrude

    c = chain(v)
    n = _strands(v)
    pts = roller_path(v)
    b1, b2, b3, h2, h3 = c["b1"], c["b2"], c["b3"], c["h2"], c["h3"]
    t_in, t_out = (b2 - b1) / 2, (b2 - b1) / 2
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    solids = []
    for s in range(n):
        zc = (s - (n - 1) / 2) * (c["pt"] or 0)
        for k, (x, y) in enumerate(pts):
            solids.append(Pos(x, y, zc - b1 / 2) * Cylinder(c["d1"] / 2, b1, align=mn))
            nx, ny = pts[(k + 1) % len(pts)]
            length, ang = math.dist((x, y), (nx, ny)), math.degrees(math.atan2(ny - y, nx - x))
            inner = k % 2 == 0
            h, t, z_in = (h2, t_in, b1 / 2) if inner else (h3, t_out, b3 / 2)
            plate = extrude(SlotCenterToCenter(length, h), t)
            at = Location(((x + nx) / 2, (y + ny) / 2, 0), (0, 0, 1), ang)
            solids += [at * Pos(0, 0, zc + z_in) * plate, at * Pos(0, 0, zc - z_in - t) * plate]
    return Compound(children=solids)


def chain_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])}  # the drive sprocket's axis: mate coaxial to it, angle 0


def chain_bbox(v: Values):
    return None, None, None  # follows the sprockets; the chain check compares it with them


def chain_looked_up(v: Values) -> list[tuple]:
    c = chain(v)
    if c is None or not all(v.get(k) for k in ("drive_teeth", "driven_teeth", "centre_distance_mm")):
        return []
    X = link_count(c["p"], int(v["drive_teeth"]), int(v["driven_teeth"]), float(v["centre_distance_mm"]))
    return [("link_count", "链节数 X", round(X, 2), None, "table 14-2-2: X = (z1+z2)/2 + 2a/p + f3·p/a"),
            ("rollers_modelled", "模型滚子数", len(roller_path(v)), None, "rollers placed round the loop")]


def chain_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("chain_number") and chain(v) is None:
        return [("chain_number", f"GB/T 1243 没有链号 {v['chain_number']}", chain_options(v))]
    return []


def specs(P, M) -> dict[str, Any]:
    cn = P("chain_number", "链号", None, "str", required=True, options=chain_options)
    return {
        "sprocket": M("Roller chain sprocket (GB/T 1243)", [
            cn, P("teeth", "齿数", None, "int", required=True), P("strands", "排数", None, "int", default=1), P("bore_diameter_mm", "轴孔直径"),
            keyways.param(P)],
            sprocket_frames, sprocket_gen, sprocket_bbox,
            "axis (mid tooth width: mate coaxial to a shaft; chain mate between two sprockets' axis), bore, top, bottom; "
            "pitch diameter, tip and root diameters and tooth width come from GB/T 1243 by chain number and teeth",
            conflicts=sprocket_conflicts, looked_up=sprocket_looked_up),
        "roller_chain": M("Roller chain running on two sprockets (GB/T 1243)", [
            cn, P("drive_teeth", "主动链轮齿数 z1", None, "int", required=True), P("driven_teeth", "从动链轮齿数 z2", None, "int", required=True),
            P("centre_distance_mm", "中心距 a", required=True), P("direction_deg", "从动轮方向", "deg", default=0),
            P("strands", "排数", None, "int", default=1)],
            chain_frames, chain_gen, chain_bbox,
            "axis (drive sprocket axis): mate coaxial to the drive sprocket with angle 0; direction_deg must equal the chain mate's angle; "
            "rollers sit in the tooth spaces",
            conflicts=chain_conflicts, looked_up=chain_looked_up),
    }
