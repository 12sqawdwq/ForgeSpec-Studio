"""V-belt pulleys (datum width system). The groove section comes from GB/T 10412 by groove type, the
groove angle from the datum diameter range the standard gives for it, and the datum diameter must be
one the series (table 14-1-10) marks for that groove type.

Simplified, labelled: the standard fixes the groove and rim; the body inside the rim is a choice. A
pulley whose datum diameter is under 3x its hub is solid; a larger one gets a web 0.3 x the face
width thick and a hub 1.8 x the bore (or 0.3 x dd without a bore).
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
GROOVES = ("Y", "Z", "SPZ", "A", "SPA", "B", "SPB", "C", "SPC", "D", "E")


def groove(v: Values) -> dict | None:
    return library.get("GB/T 10412", str(v.get("groove_type") or "").upper())


def series(g: str) -> list[float]:
    return [r["dd"] for r in library.rows("GB/T 10412 diameters") if r.get(g)]


def groove_angle(g: dict, dd: float) -> float:
    """The groove angle whose printed datum diameter range ('≤118', '>118') holds dd."""
    for angle, lim in g["phi_limits"].items():
        m = re.fullmatch(r"([≤>])(\d+(?:\.\d+)?)", lim)
        if m and ((m.group(1) == "≤" and dd <= float(m.group(2))) or (m.group(1) == ">" and dd > float(m.group(2)))):
            return float(angle)
    raise ValueError(f"no groove angle for {g['designation']} at dd {dd:g}")


def dims(v: Values) -> dict:
    g = groove(v)
    if g is None:
        raise ValueError(f"GB/T 10412 has no groove type {v.get('groove_type')}")
    dd, z = float(v["datum_diameter_mm"]), int(v.get("grooves") or 1)
    phi = groove_angle(g, dd)
    return {"g": g, "dd": dd, "z": z, "phi": phi, "da": dd + 2 * g["ha_min"], "df": dd - 2 * g["hf_min"],
            "B": (z - 1) * g["e"] + 2 * g["f_min"]}


def diameter_options(v: Values) -> list[tuple[str, str, bool]]:
    g = str(v.get("groove_type") or "A").upper()
    want = float(v.get("datum_diameter_mm") or 0) or (series(g) or [100])[0]
    near = sorted(series(g), key=lambda d: abs(d - want))[:3]
    return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(near)]


def groove_options(v: Values) -> list[tuple[str, str, bool]]:
    return [(g, g, g == "A") for g in ("Z", "A", "B", "SPZ", "SPA")]


def conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("groove_type"):
        return []
    if groove(v) is None:
        return [("groove_type", f"GB/T 10412 没有槽型 {v['groove_type']}", groove_options(v))]
    g = str(v["groove_type"]).upper()
    if v.get("datum_diameter_mm") and float(v["datum_diameter_mm"]) not in series(g):
        return [("datum_diameter_mm", f"基准直径 {float(v['datum_diameter_mm']):g} mm 不在 {g} 型带轮的直径系列中（表 14-1-10）", diameter_options(v))]
    if v.get("datum_diameter_mm") and v.get("bore_diameter_mm"):
        x = dims(v)
        if float(v["bore_diameter_mm"]) >= x["df"] - 2 * x["g"]["delta_min"]:
            return [("bore_diameter_mm", f"轴孔太大：要小于槽底直径 {x['df']:g} mm 减去两倍轮缘厚 {x['g']['delta_min']:g} mm", [])]
    return []


def looked_up(v: Values) -> list[tuple]:
    if not v.get("datum_diameter_mm") or groove(v) is None or float(v["datum_diameter_mm"]) not in series(str(v["groove_type"]).upper()):
        return []
    x = dims(v)
    rule = f"GB/T 10412 {x['g']['designation']}"
    return [("outer_diameter_mm", "外径 da", x["da"], "mm", f"{rule}: da = dd + 2 ha"),
            ("groove_angle_deg", "轮槽角 φ", x["phi"], "deg", f"{rule}: dd {x['dd']:g}"),
            ("groove_pitch_mm", "槽间距 e", x["g"]["e"], "mm", rule),
            ("face_width_mm", "轮宽 B", x["B"], "mm", f"{rule}: B = (z - 1) e + 2 f"),
            ("datum_width_mm", "基准宽度 bd", x["g"]["bd"], "mm", rule)]


def frames(v: Values):
    B = dims(v)["B"]
    return {
        "axis": ("axis", [Frame((0, 0, B / 2), UP, PX)]),  # mid face width: mate coaxial to a shaft
        "bore": ("hole", [Frame((0, 0, 0), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
        "top": ("plane", [Frame((0, 0, B), UP, PX)]),
    }


def gen(v: Values):
    from build123d import Axis, Plane, Polyline, make_face, revolve

    x = dims(v)
    g, B = x["g"], x["B"]
    ra, rf, tan = x["da"] / 2, x["df"] / 2, math.tan(math.radians(x["phi"] / 2))
    w_top, w_bot = g["bd"] + 2 * g["ha_min"] * tan, g["bd"] - 2 * g["hf_min"] * tan
    bore = float(v.get("bore_diameter_mm") or 0)
    hub = max(1.8 * bore, 0.3 * x["dd"]) if bore else 0.3 * x["dd"]
    rim_in = rf - g["delta_min"]
    webbed = x["dd"] > 3 * hub and rim_in > hub / 2 + 5
    web = 0.3 * B
    # Section in the XZ plane (x = radius, z = axial), outer edge first, then the inside, then back.
    pts = [(bore / 2, 0.0), (ra, 0.0)]
    for k in range(x["z"]):
        zc = g["f_min"] + k * g["e"]
        pts += [(ra, zc - w_top / 2), (rf, zc - w_bot / 2), (rf, zc + w_bot / 2), (ra, zc + w_top / 2)]
    pts += [(ra, B)]
    if webbed:
        pts += [(rim_in, B), (rim_in, (B + web) / 2), (hub / 2, (B + web) / 2), (hub / 2, B), (bore / 2, B)]
        inner = [(hub / 2, 0.0), (hub / 2, (B - web) / 2), (rim_in, (B - web) / 2), (rim_in, 0.0)]
        pts = [pts[0], *inner, *pts[1:]]
    else:
        pts += [(bore / 2, B)]
    face = make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True))
    return revolve(face, Axis.Z, 360)


def bbox(v: Values):
    x = dims(v)
    return x["da"], x["da"], x["B"]


# V-belt sections (top width b, height h) by belt type, from handbook table 14-1-2 (GB/T 11544—2012
# and GB/T 13575.2—2008). The belt angle is 40 deg; the belt top sits ha above the datum line.
BELT_SECTION = {"Y": (6.0, 4.0), "Z": (10.0, 6.0), "A": (13.0, 8.0), "B": (17.0, 11.0), "C": (22.0, 14.0), "D": (32.0, 19.0),
                "E": (38.0, 23.0), "SPZ": (10.0, 8.0), "SPA": (13.0, 10.0), "SPB": (17.0, 14.0), "SPC": (22.0, 18.0)}


def belt_layout(dd1: float, dd2: float, a: float) -> dict:
    """Open belt drive on datum diameters (table 14-1-15): wrap angle of the small pulley, datum
    length Ld0 = 2a + pi (dd1 + dd2) / 2 + (dd2 - dd1)^2 / (4a), and the centre distance range."""
    small, big = min(dd1, dd2), max(dd1, dd2)
    return {"alpha1": 180 - (big - small) / a * 57.3, "Ld": 2 * a + math.pi * (dd1 + dd2) / 2 + (big - small) ** 2 / (4 * a),
            "a_range": (0.7 * (dd1 + dd2), 2 * (dd1 + dd2))}


def belt_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])}  # the drive pulley's centre, groove plane; +X to the driven pulley


def belt_gen(v: Values):
    """One belt on the datum lines of a drive pulley at the origin and a driven pulley at +X: a
    trapezoid section swept round the two arcs and the two tangents. Simplified, labelled: the belt
    is drawn as it sits in the groove (flanks at the larger groove angle of the two pulleys, 0.2 mm off
    each groove flank, top at the pulley rim, height h from GB/T 11544), not as the free 40 deg belt
    section, which a groove squeezes."""
    from build123d import Line, Plane, Polyline, ThreePointArc, Wire, make_face, sweep

    t = str(v["belt_type"]).upper()
    b, h = BELT_SECTION[t]
    g = library.get("GB/T 10412", t)
    d1, d2, a = float(v["drive_datum_diameter_mm"]), float(v["driven_datum_diameter_mm"]), float(v["centre_distance_mm"])
    r1, r2 = d1 / 2, d2 / 2
    tan = math.tan(math.radians(max(groove_angle(g, d1), groove_angle(g, d2)) / 2))  # the narrower groove below the datum line
    top, bot = g["ha_min"], g["ha_min"] - h  # above / below the datum line
    w = lambda y: g["bd"] + 2 * y * tan - 0.4  # noqa: E731 - groove width at height y, less 0.2 mm a side
    beta = math.asin((r2 - r1) / a)
    th = math.pi / 2 + beta  # normal of the upper tangent at both pulleys
    p = lambda cx, r, ang: (cx + r * math.cos(ang), r * math.sin(ang))  # noqa: E731
    u1, u2, l2, l1 = p(0, r1, th), p(a, r2, th), p(a, r2, -th), p(0, r1, -th)
    path = Wire([Line(u1, u2), ThreePointArc(u2, (a + r2, 0), l2), Line(l2, l1), ThreePointArc(l1, (-r1, 0), u1)])
    # section at u1, normal to the first tangent: local x radial (out), local y along the pulley axis
    plane = Plane(origin=(*u1, 0), x_dir=(math.cos(th), math.sin(th), 0), z_dir=(math.cos(th - math.pi / 2), math.sin(th - math.pi / 2), 0))
    sec = make_face(plane * Polyline((top, -w(top) / 2), (top, w(top) / 2), (bot, w(bot) / 2), (bot, -w(bot) / 2), close=True))
    return sweep(sec, path)


def belt_bbox(v: Values):
    return None, None, None  # follows the pulleys; the belt check compares it with them


def belt_looked_up(v: Values) -> list[tuple]:
    if not all(v.get(k) for k in ("drive_datum_diameter_mm", "driven_datum_diameter_mm", "centre_distance_mm")):
        return []
    x = belt_layout(float(v["drive_datum_diameter_mm"]), float(v["driven_datum_diameter_mm"]), float(v["centre_distance_mm"]))
    return [("datum_length_mm", "基准长度 Ld0", round(x["Ld"], 1), "mm", "table 14-1-15: Ld0 = 2a + π(dd1 + dd2)/2 + (dd2 - dd1)²/4a"),
            ("wrap_angle_deg", "小带轮包角 α1", round(x["alpha1"], 1), "deg", "table 14-1-15: α1 = 180° - (dd2 - dd1)/a × 57.3°")]


def specs(P, M) -> dict[str, Any]:
    return {
        "v_belt": M("V-belt running on two pulleys (GB/T 11544 section)", [
            P("belt_type", "带型", None, "str", required=True, choices=GROOVES),
            P("drive_datum_diameter_mm", "主动轮基准直径 dd1", required=True), P("driven_datum_diameter_mm", "从动轮基准直径 dd2", required=True),
            P("centre_distance_mm", "中心距 a", required=True)],
            belt_frames, belt_gen, belt_bbox,
            "axis (drive pulley centre in the groove plane, +X towards the driven pulley): mate coaxial to the drive pulley's axis with the "
            "belt mate's angle; datum length and wrap angle are reported",
            looked_up=belt_looked_up),
        "v_belt_pulley": M("V-belt pulley (GB/T 10412 grooves, datum width system)", [
            P("groove_type", "槽型", None, "str", required=True, choices=GROOVES, options=groove_options),
            P("datum_diameter_mm", "基准直径 dd", required=True, options=diameter_options),
            P("grooves", "槽数", None, "int", default=1), P("bore_diameter_mm", "轴孔直径")],
            frames, gen, bbox,
            "axis (mid face width: mate coaxial to a shaft), bore, top, bottom; groove section, groove angle, outer diameter and "
            "face width come from GB/T 10412 by groove type, datum diameter and groove count; the datum diameter must be in the series",
            conflicts=conflicts, looked_up=looked_up),
    }
