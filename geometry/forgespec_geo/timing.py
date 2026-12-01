"""Synchronous (timing) belt drives: pulleys and belts from the GB/T 11616 dataset (trapezoidal MXL to
XXH; arc tooth 3M to 20M after JB/T 7512), pitch diameter d = z pb / pi, outside diameter
d0 = d - 2 delta, pulley width b''f (no flanges), and the drive rules of table 14-1-65.

Simplified, labelled: the trapezoidal pulley groove is the straight-sided form of table 14-1-57
without its radii, the arc-tooth groove is a slot of width s ending in a circle of radius R; belt
teeth are trapezoids (arc teeth: a slot ending in a circle that fits the groove); the belt teeth near
the tangent points are left out where a straight-span tooth would cut a pulley tip (the band is
still continuous), and pulley flanges are not modelled.
"""

from __future__ import annotations

import math
from typing import Any

from . import keyways, library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
STD = "GB/T 11616"
MIN_TEETH = 10  # table 14-1-67: the smallest minimum tooth count of any type


def belt(v: Values) -> dict | None:
    return library.get(STD, str(v.get("belt_type") or "").upper().replace("M", "M"))


def _width(v: Values, b: dict) -> float:
    return float(v.get("belt_width_mm") or b["widths"][0])


def pulley_dims(v: Values) -> dict:
    b = belt(v)
    if b is None:
        raise ValueError(f"GB/T 11616 has no belt type {v.get('belt_type')}")
    z = int(v["teeth"])
    d = z * b["pb"] / math.pi
    w = _width(v, b)
    return {"b": b, "z": z, "d": d, "d0": d - b["two_delta"], "bs": w, "B": b["pulley_width"][f"{w:g}"]}


def type_options(v: Values) -> list[tuple[str, str, bool]]:
    return [(t, t, t == "5M") for t in ("XL", "L", "H", "3M", "5M", "8M")]


def width_options(v: Values) -> list[tuple[str, str, bool]]:
    b = belt(v)
    return [(f"{w:g} mm", f"{w:g}", i == 0) for i, w in enumerate((b or {"widths": []})["widths"])]


def pulley_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("belt_type"):
        return []
    b = belt(v)
    if b is None:
        return [("belt_type", f"同步带标准里没有型号 {v['belt_type']}", type_options(v))]
    if v.get("belt_width_mm") and f"{float(v['belt_width_mm']):g}" not in b["pulley_width"]:
        return [("belt_width_mm", f"{b['designation']} 型没有 {float(v['belt_width_mm']):g} mm 的标准带宽", width_options(v))]
    if v.get("teeth") and int(v["teeth"]) < MIN_TEETH:
        return [("teeth", f"带轮齿数不少于 {MIN_TEETH}（表 14-1-67，转速越高最少齿数越多）", [(s, s, s == "20") for s in ("16", "20", "24")])]
    if v.get("teeth") and v.get("bore_diameter_mm") and float(v["bore_diameter_mm"]) > pulley_dims(v)["d0"] - 2 * b["pulley_hg"] - 6:
        return [("bore_diameter_mm", "轴孔太大：齿槽底下至少留 3 mm 壁厚", [])]
    if v.get("teeth"):
        return keyways.conflicts(v, pulley_dims(v)["d0"] / 2 - b["pulley_hg"])
    return []


def pulley_looked_up(v: Values) -> list[tuple]:
    if not v.get("teeth") or pulley_conflicts(v) or belt(v) is None:
        return []
    x = pulley_dims(v)
    rule = f"{STD} {x['b']['designation']}"
    return [("pitch_mm", "节距 pb", x["b"]["pb"], "mm", rule), ("pitch_diameter_mm", "节径 d", round(x["d"], 3), "mm", f"{rule}: d = z·pb/π"),
            ("outer_diameter_mm", "外径 d0", round(x["d0"], 3), "mm", f"{rule}: d0 = d - 2δ, 2δ = {x['b']['two_delta']:g}"),
            ("pulley_width_mm", "轮宽 b''f", x["B"], "mm", f"table 14-1-61: belt width {x['bs']:g}, no flanges"), *keyways.looked_up(v)]


def pulley_frames(v: Values):
    B = pulley_dims(v)["B"]
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),  # mid width: the belt mate and the belt refer to it
        "bore": ("hole", [Frame((0, 0, -B / 2), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, -B / 2), DOWN, PX)]),
        "top": ("plane", [Frame((0, 0, B / 2), UP, PX)]),
    }


def _groove(b: dict, r0: float, ang: float):
    """Pulley groove at angle ang (rad), cut from the tip circle r0 inward."""
    from build123d import Circle, Polygon, Pos, Rectangle, Rot

    hg, out = b["pulley_hg"], 1.0  # the cutter reaches 1 mm past the tip
    if b["system"] == "trapezoidal":
        half_b, t = b["pulley_bw"] / 2, math.tan(math.radians(b["pulley_phi"]))
        shape = Polygon((r0 - hg, -half_b), (r0 - hg, half_b), (r0 + out, half_b + (hg + out) * t), (r0 + out, -half_b - (hg + out) * t), align=None)
    else:
        R, sg = b["pulley_R"], b["pulley_sg"]
        c = r0 - hg + R
        shape = Pos(c, 0) * Circle(R) + Pos((c + r0 + out) / 2, 0) * Rectangle(r0 + out - c, sg)
    return Rot(0, 0, math.degrees(ang)) * shape


def pulley_gen(v: Values):
    from build123d import Circle, Pos, extrude

    x = pulley_dims(v)
    r0 = x["d0"] / 2
    profile = Circle(r0)
    for k in range(x["z"]):
        profile -= _groove(x["b"], r0, 2 * math.pi * k / x["z"])
    bore = float(v.get("bore_diameter_mm") or 0)
    if bore:
        profile -= Circle(bore / 2)
    body = Pos(0, 0, -x["B"] / 2) * extrude(profile, x["B"])
    return keyways.cut(body, bore, -x["B"] / 2, x["B"]) if bore and keyways.wanted(v) else body


def pulley_bbox(v: Values):
    return None, None, pulley_dims(v)["B"]  # grooves trim the outside diameter: only the width is checked


# ---- belt and drive -----------------------------------------------------------------------------

def layout(b: dict, z1: int, z2: int, a: float) -> dict:
    """Table 14-1-65: pitch length Lp = 2a cos(phi) + pi (d1 + d2)/2 + phi (d2 - d1), belt teeth Lp / pb,
    teeth in mesh on the small pulley z1 alpha1 / 360."""
    d1, d2 = z1 * b["pb"] / math.pi, z2 * b["pb"] / math.pi
    small, big = min(d1, d2), max(d1, d2)
    phi = math.asin((big - small) / (2 * a))
    Lp = 2 * a * math.cos(phi) + math.pi * (d1 + d2) / 2 + phi * (big - small)
    alpha1 = 180 - 2 * math.degrees(phi)
    return {"Lp": Lp, "teeth": Lp / b["pb"], "alpha1": alpha1, "in_mesh": min(z1, z2) * alpha1 / 360, "a_range": (0.7 * (d1 + d2), 2 * (d1 + d2))}


def belt_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])}  # the drive pulley's axis: mate coaxial, angle 0


def belt_bbox(v: Values):
    return None, None, None


def belt_gen(v: Values):
    from build123d import Circle, Compound, Line, Location, Plane, Polygon, Pos, Rectangle, ThreePointArc, Wire, extrude, make_face, sweep

    b = belt(v)
    z1, z2, a = int(v["drive_teeth"]), int(v["driven_teeth"]), float(v["centre_distance_mm"])
    phi_dir = math.radians(float(v.get("direction_deg") or 0))
    bs = _width(v, b)
    gap = 0.05  # band clear of the pulley tips
    r1, r2 = (z * b["pb"] / math.pi / 2 - b["two_delta"] / 2 for z in (z1, z2))  # tip radii
    tb = b["hs"] - b["ht"]
    beta = math.asin((r2 - r1) / a)
    th = math.pi / 2 + beta
    rot = Location((0, 0, 0), (0, 0, 1), math.degrees(phi_dir))

    def loop(ra, rb):  # closed path round two circles centred at 0 and a on X
        p = lambda cx, r, ang: (cx + r * math.cos(ang), r * math.sin(ang))  # noqa: E731
        u1, u2, l2, l1 = p(0, ra, th), p(a, rb, th), p(a, rb, -th), p(0, ra, -th)
        return Wire([Line(u1, u2), ThreePointArc(u2, (a + rb, 0), l2), Line(l2, l1), ThreePointArc(l1, (-ra, 0), u1)]), u1

    path, u1 = loop(r1 + gap + tb / 2, r2 + gap + tb / 2)
    plane = Plane(origin=(*u1, 0), x_dir=(math.cos(th), math.sin(th), 0), z_dir=(math.cos(th - math.pi / 2), math.sin(th - math.pi / 2), 0))
    band = sweep(make_face(plane * Rectangle(tb, bs)), path)

    # tooth section in a local frame: x radial (root at x = 0, tip at x = -ht), y along the belt
    ht, s = b["ht"], b["s"]
    if b["system"] == "trapezoidal":
        tip = s - 2 * ht * math.tan(math.radians(b["two_beta"] / 2))
        sec = Polygon((0, -s / 2), (0, s / 2), (-ht, tip / 2), (-ht, -tip / 2), align=None)
    else:
        rt = min(s / 2, b["pulley_R"] - 0.05)
        sec = Pos(-(ht - rt), 0) * Circle(rt) + Pos(-(ht - rt) / 2, 0) * Rectangle(ht - rt, 2 * rt)
    tooth = Pos(0, 0, -bs / 2) * extrude(sec, bs)

    def place(cx, cy, ang):  # root on the band at (cx, cy), radial direction ang
        return Location((cx, cy, 0), (0, 0, 1), math.degrees(ang)) * tooth

    teeth = []
    tau = 2 * math.pi
    for (cx, r, z, lo, hi) in ((0.0, r1, z1, th, tau - th), (a, r2, z2, -th, th)):
        step = tau / z
        # the belt is drawn with the driven pulley on +X and turned to direction_deg afterwards, so the
        # pulley grooves (fixed at k step in the pulley frame) sit at k step - direction here
        k = math.ceil((lo + phi_dir) / step + 1e-9)
        while k * step - phi_dir < hi - 1e-9:
            t = k * step - phi_dir
            teeth.append(place(cx + (r + gap) * math.cos(t), (r + gap) * math.sin(t), t))
            k += 1
    # straight spans: teeth only where they clear the pulley tips (see the module note)
    for sgn in (1, -1):
        n = (math.cos(sgn * th), math.sin(sgn * th))
        p0 = (r1 * n[0], r1 * n[1])
        p1 = (a + r2 * n[0], r2 * n[1])
        L = math.dist(p0, p1)
        e = ((p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L)
        m1, m2 = (math.sqrt(2 * r * ht) + b["pb"] / 2 for r in (r1, r2))
        x = m1
        while x <= L - m2:
            teeth.append(place(p0[0] + (gap) * n[0] + x * e[0], p0[1] + gap * n[1] + x * e[1], math.atan2(n[1], n[0])))
            x += b["pb"]
    return rot * Compound(children=[band, *teeth])


def belt_looked_up(v: Values) -> list[tuple]:
    b = belt(v)
    if b is None or not all(v.get(k) for k in ("drive_teeth", "driven_teeth", "centre_distance_mm")):
        return []
    x = layout(b, int(v["drive_teeth"]), int(v["driven_teeth"]), float(v["centre_distance_mm"]))
    return [("pitch_length_mm", "节线长 Lp", round(x["Lp"], 2), "mm", "table 14-1-65: Lp = 2a·cosφ + π(d1+d2)/2 + φ(d2-d1)"),
            ("belt_teeth", "带齿数 zb", round(x["teeth"], 2), None, "Lp / pb"),
            ("teeth_in_mesh", "小带轮啮合齿数 zm", round(x["in_mesh"], 1), None, "z1·α1/360")]


def belt_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("belt_type") and belt(v) is None:
        return [("belt_type", f"同步带标准里没有型号 {v['belt_type']}", type_options(v))]
    return []


def specs(P, M) -> dict[str, Any]:
    t = P("belt_type", "带型", None, "str", required=True, options=type_options)
    w = P("belt_width_mm", "带宽", options=width_options)
    return {
        "timing_pulley": M("Synchronous belt pulley (GB/T 11361 / JB/T 7512)", [
            t, P("teeth", "齿数", None, "int", required=True), w, P("bore_diameter_mm", "轴孔直径"), keyways.param(P)],
            pulley_frames, pulley_gen, pulley_bbox,
            "axis (mid width: mate coaxial to a shaft; belt mate between two pulleys' axis), bore, top, bottom; "
            "pitch and outside diameters and width come from the standard by belt type, teeth and belt width",
            conflicts=pulley_conflicts, looked_up=pulley_looked_up),
        "timing_belt": M("Synchronous belt running on two pulleys", [
            t, P("drive_teeth", "主动轮齿数 z1", None, "int", required=True), P("driven_teeth", "从动轮齿数 z2", None, "int", required=True),
            P("centre_distance_mm", "中心距 a", required=True), P("direction_deg", "从动轮方向", "deg", default=0), w],
            belt_frames, belt_gen, belt_bbox,
            "axis (drive pulley axis): mate coaxial to the drive pulley with angle 0; direction_deg equals the belt mate's angle",
            conflicts=belt_conflicts, looked_up=belt_looked_up),
    }
