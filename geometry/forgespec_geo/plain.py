"""Plain bearings. Every table dimension comes from the standards library: a JB/T 2560 HZ solid plummer
block holding a JB/ZQ 4613 type B bush (oil hole and groove), and GB/T 9163 radial spherical plain
bearings.

Layouts: the plain bearing housing stands on z = 0 with the shaft axis along Y at the centre height h,
the oil cup thread d2 on top at z = H; a spherical plain bearing has its axis along Z with its faces at
z = 0 and z = B. Simplified, labelled: the table gives the housing's outline dimensions only, so the
body is a base L x b x H1 joined to a boss of radius R; the bolt holes are round at the printed d1; the
oil groove and the bush-to-housing set screw are not modelled, and the oil path is a d1 hole through
the bush under a tapping-size hole for the oil cup thread.
"""

from __future__ import annotations

import re
from typing import Any

from . import library
from .housings import bolt_for_hole
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
AXIS_Y = (0.0, 1.0, 0.0)
HOUSING, BUSH, SPHERICAL = "JB/T 2560", "JB/ZQ 4613", "GB/T 9163"


def _ok(standard: str) -> list[dict]:
    return [r for r in library.rows(standard) if r.get("status") != "unverified"]


def rows_for(v: Values) -> tuple[dict, dict] | None:
    d = float(v.get("bore_diameter_mm") or 0)
    h = next((r for r in _ok(HOUSING) if r["d"] == d), None)
    b = next((r for r in _ok(BUSH) if r["d"] == d), None)
    return (h, b) if h and b and abs(h["D"] - b["D"]) < 1e-6 and b["B_oil"] else None


def _rows(v: Values) -> tuple[dict, dict]:
    r = rows_for(v)
    if r is None:
        raise ValueError(f"{HOUSING} / {BUSH} have no housing and type B bush for a {v.get('bore_diameter_mm')} mm journal")
    return r


def _bore_options(v: Values) -> list[tuple[str, str, bool]]:
    want = float(v.get("bore_diameter_mm") or 50)
    bores = sorted((r["d"] for r in _ok(HOUSING) if rows_for({"bore_diameter_mm": r["d"]})), key=lambda d: abs(d - want))[:3]
    return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(bores)]


def _conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("bore_diameter_mm"):
        return []
    found = rows_for(v)
    if found is None:
        return [("bore_diameter_mm", f"{HOUSING} HZ 座没有 {float(v['bore_diameter_mm']):g} mm 轴颈，需取标准内径", _bore_options(v))]
    h, b = found
    out = []
    if v.get("bush_length_mm") and abs(float(v["bush_length_mm"]) - b["B_oil"]) > 1e-6:
        out.append(("bush_length_mm", f"{BUSH} B 型轴套（配 {h['designation']}）长 {b['B_oil']:g} mm，不是 {float(v['bush_length_mm']):g} mm",
                    [(f"{b['B_oil']:g} mm (B 型，与座宽 B 同)", f"{b['B_oil']:g}", True)]))
    if v.get("bush_wall_mm") and abs(float(v["bush_wall_mm"]) - (b["D"] - b["d"]) / 2) > 1e-6:
        out.append(("bush_wall_mm", f"{BUSH} 内径 {b['d']:g} 轴套壁厚为 {(b['D'] - b['d']) / 2:g} mm",
                    [(f"{(b['D'] - b['d']) / 2:g} mm", f"{(b['D'] - b['d']) / 2:g}", True)]))
    return out


def _holes(v: Values) -> dict:
    from .engine import HoleSet

    h, _ = _rows(v)
    pts = [((s * h["L1"] / 2, 0.0, h["H1"]), (0.0, 0.0, -1.0)) for s in (1, -1)]
    return {"bolt_holes": HoleSet(pts, h["H1"], bolt_for_hole(h["d1"]), "clearance", h["d1"])}


def frames(v: Values):
    from .engine import hole_frames_of

    h, _ = _rows(v)
    c = (0.0, 0.0, h["h"])
    return {"axis": ("axis", [Frame(c, AXIS_Y, PX)]), "bore": ("hole", [Frame(c, AXIS_Y, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "oil_cup": ("hole", [Frame((0, 0, h["H"]), UP, PX)]), **hole_frames_of(_holes(v))}


def _oil_thread_d(h: dict) -> float:
    return float(re.match(r"M(\d+)", h["oil_cup_thread"]).group(1))


def gen(v: Values):
    from build123d import Align, Box, Cylinder, Location, Pos

    from .engine import drill

    h, b = _rows(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    along_y = Location((0, 0, h["h"]), (90, 0, 0))
    body = Box(h["L"], h["b"], h["H1"], align=mn) + Pos(0, 0, h["H1"]) * Box(2 * h["R"], h["B"], h["h"] - h["H1"], align=mn)
    body += along_y * Cylinder(h["R"], h["B"])
    top = h["H"] - h["h"] - h["R"]
    if top > 0:  # oil cup boss up to the printed height H
        body += Pos(0, 0, h["h"] + h["R"] - 1) * Cylinder(_oil_thread_d(h) * 0.9, top + 1, align=mn)
    body -= along_y * Cylinder(b["D"] / 2, h["B"] + 2)
    body -= Pos(0, 0, h["h"]) * Cylinder(0.85 * _oil_thread_d(h) / 2, h["H"] - h["h"] + 1, align=mn)  # tapping size, simplified
    bush = along_y * (Cylinder(b["D"] / 2, b["B_oil"]) - Cylinder(b["d"] / 2, b["B_oil"] + 2))
    bush -= Pos(0, 0, h["h"]) * Cylinder(b["oil_hole_d1"] / 2, b["D"], align=mn)
    body += bush
    for holes in _holes(v).values():
        body = drill(body, holes)
    return body


def bbox(v: Values):
    h, _ = _rows(v)
    return h["L"], max(h["B"], h["b"]), h["H"]


def problems(v: Values, journal_diameter: float | None = None) -> list[str]:
    """Self-checks: the journal runs with clearance in the bore (d H8), the bush fills the housing bore
    and its width, and the bush oil hole lies under the oil cup thread so the oil path is open."""
    h, b = _rows(v)
    out = []
    if journal_diameter is not None and journal_diameter > b["d"] + 1e-9:
        out.append(f"journal Ø{journal_diameter:g} > bush bore Ø{b['d']:g}: no running clearance")
    if abs(b["D"] - h["D"]) > 1e-6 or abs(b["B_oil"] - h["B"]) > 1e-6:
        out.append(f"bush {b['D']:g} x {b['B_oil']:g} does not fill the housing bore {h['D']:g} x {h['B']:g}")
    if not (0 < b["oil_hole_d1"] < 0.85 * _oil_thread_d(h) + 1e-9):
        out.append(f"bush oil hole Ø{b['oil_hole_d1']:g} is not under the oil cup thread {h['oil_cup_thread']}")
    return out


def looked_up(v: Values) -> list[tuple]:
    found = rows_for(v)
    if found is None:
        return []
    h, b = found
    rule, brule = f"{HOUSING} {h['designation']}", f"{BUSH} B{b['d']:g}x{b['D']:g}x{b['B_oil']:g}"
    return [("size", "轴承座", h["designation"], None, rule), ("bush", "轴套", f"B{b['d']:g}x{b['D']:g}x{b['B_oil']:g}", None, f"{BUSH} type B fits JB/T 2560 (note 3)"),
            ("bush_outer_diameter_mm", "轴套外径 D", b["D"], "mm", brule), ("bush_wall_mm", "轴套壁厚", (b["D"] - b["d"]) / 2, "mm", brule),
            ("bush_length_mm", "轴套长 B", b["B_oil"], "mm", brule), ("oil_hole_mm", "油孔 d1", b["oil_hole_d1"], "mm", brule),
            ("centre_height_mm", "中心高 h", h["h"], "mm", rule), ("height_mm", "总高 H", h["H"], "mm", rule), ("length_mm", "总长 L", h["L"], "mm", rule),
            ("bolt_spacing_mm", "螺栓孔距 L1", h["L1"], "mm", rule), ("bolt_hole_mm", "螺栓孔 d1", h["d1"], "mm", rule),
            ("bolt_size", "地脚螺栓", bolt_for_hole(h["d1"]), None, f"largest first-choice thread through d1 {h['d1']:g} with 0.5 mm to spare (simplified)"),
            ("oil_cup_thread", "油杯螺纹 d2", h["oil_cup_thread"], None, rule), ("bore_fit", "轴孔公差", "H8", None, rule)]


def sph_row(v: Values) -> dict | None:
    code = str(v.get("bearing") or "").upper().replace(" ", "")
    if code:
        return next((r for r in _ok(SPHERICAL) if r["designation"].upper() == code), None)
    d = float(v.get("bore_diameter_mm") or 0)
    return next((r for r in _ok(SPHERICAL) if r["d"] == d and re.fullmatch(r"GE\d+ES?", r["designation"])), None)


def _sph(v: Values) -> dict:
    r = sph_row(v)
    if r is None:
        raise ValueError(f"{SPHERICAL} has no bearing {v.get('bearing') or v.get('bore_diameter_mm')}")
    return r


def _sph_options(v: Values) -> list[tuple[str, str, bool]]:
    want = float(v.get("bore_diameter_mm") or 30)
    rows = sorted((r for r in _ok(SPHERICAL) if re.fullmatch(r"GE\d+ES?", r["designation"])), key=lambda r: abs(r["d"] - want))[:3]
    return [(f"{r['designation']} (d {r['d']:g}, D {r['D']:g})", r["designation"], i == 0) for i, r in enumerate(rows)]


def _sph_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not (v.get("bearing") or v.get("bore_diameter_mm")) or sph_row(v):
        return []
    name = "bearing" if v.get("bearing") else "bore_diameter_mm"
    return [(name, f"{SPHERICAL} 没有 {v.get(name)} 的向心关节轴承，需取标准型号", _sph_options(v))]


def sph_frames(v: Values):
    r = _sph(v)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "bore": ("hole", [Frame((0, 0, 0), UP, PX)]),
            "seat": ("axis", [Frame((0, 0, r["B"] / 2), UP, PX)]), "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, r["B"]), UP, PX)])}


def sph_gen(v: Values):
    """Inner ring: the sphere dk cut to width B with bore d; outer ring: D x C with the sphere removed."""
    from build123d import Align, Cylinder, Pos, Sphere

    r = _sph(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    mid = Pos(0, 0, r["B"] / 2)
    inner = (mid * Sphere(r["dk"] / 2)) & Cylinder(r["dk"] / 2, r["B"], align=mn)
    inner -= Cylinder(r["d"] / 2, r["B"], align=mn)
    outer = Pos(0, 0, (r["B"] - r["C"]) / 2) * Cylinder(r["D"] / 2, r["C"], align=mn) - mid * Sphere(r["dk"] / 2 + 0.05)
    return inner + outer


def sph_bbox(v: Values):
    r = _sph(v)
    return r["D"], r["D"], r["B"]


def sph_looked_up(v: Values) -> list[tuple]:
    r = sph_row(v)
    if r is None:
        return []
    rule = f"{SPHERICAL} {r['designation']}"
    return [("bearing", "关节轴承", r["designation"], None, rule), ("inner_diameter_mm", "内径 d", r["d"], "mm", rule),
            ("outer_diameter_mm", "外径 D", r["D"], "mm", rule), ("inner_width_mm", "内圈宽 B", r["B"], "mm", rule),
            ("outer_width_mm", "外圈宽 C", r["C"], "mm", rule), ("sphere_diameter_mm", "球径 dk", r["dk"], "mm", rule),
            ("tilt_deg", "倾斜角 α", r["alpha_deg"], "deg", rule), ("dynamic_load_kN", "额定动载荷 Cr", r["Cr_kN"], "kN", rule)]


def specs(P, M) -> dict[str, Any]:
    return {
        "plain_bearing": M("Solid plain bearing housing with bush (JB/T 2560 HZ, JB/ZQ 4613 type B)", [
            P("bore_diameter_mm", "轴颈直径", required=True, options=_bore_options),
            P("bush_length_mm", "轴套长度", "mm"), P("bush_wall_mm", "轴套壁厚", "mm")],
            frames, gen, bbox,
            "axis / bore (journal axis along Y at centre height h: mate a shaft coaxial), bottom / mount (z = 0), oil_cup (top, thread d2), "
            "bolt_holes (printed hole d1; bolts of the reported bolt_size); housing, bush and every dimension come from JB/T 2560 and JB/ZQ 4613 by journal",
            holes=_holes, hole_names=("bolt_holes",), conflicts=_conflicts, looked_up=looked_up),
        "spherical_plain_bearing": M("Radial spherical plain bearing (GB/T 9163 GE..ES)", [
            P("bearing", "轴承型号", None, "str", options=_sph_options), P("bore_diameter_mm", "内径")],
            sph_frames, sph_gen, sph_bbox,
            "axis / bore (along Z, faces z = 0 and B: mate a pin coaxial), seat (centre: mate a housing eye coaxial); every dimension from GB/T 9163",
            conflicts=_sph_conflicts, looked_up=sph_looked_up),
    }
