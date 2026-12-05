"""Bearing housings. Every table dimension comes from the standards library: GB/T 7810 housed insert
bearing units (cast pillow block UCP, square flange UCFU, rhombus flange UCFLU, and their UEL
eccentric-collar versions) and GB/T 7813 SN split plummer blocks, which take a separate GB/T 281 /
GB/T 288 bearing mated coaxial to their seat.

Layouts: a pillow block or plummer block stands on z = 0 with the shaft axis along Y at the centre
height H; a flange unit's mounting face is z = 0 with the axis along Z and the bearing centre at
z = A2. Simplified, labelled: the tables give mounting dimensions only, so the housing body (a boss
of radius D/2 + max(4, 0.12 D) joined to the base by a web), the insert bearing's inner ring outside
diameter (d + 0.35 (D - d)) and round bolt holes at the printed hole width N stand for the cast shapes
and slots."""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
AXIS_Y = (0.0, 1.0, 0.0)
UNIT_TYPES = ("UCP", "UCFU", "UCFLU")
SN = "GB/T 7813"
UNITS = "GB/T 7810"
# GB/T 193 first-choice coarse threads: a housing bolt is the largest that passes the printed hole N
# with 0.5 mm to spare (simplified, labelled: the tables print the hole, not the bolt).
BOLTS = (5, 6, 8, 10, 12, 16, 20, 24, 30, 36, 42, 48)


def _ok(standard: str) -> list[dict]:
    return [r for r in library.rows(standard) if r.get("status") != "unverified"]


def bolt_for_hole(n: float) -> str:
    return f"M{max((d for d in BOLTS if d <= n - 0.5), default=BOLTS[0])}"


# ---- GB/T 7810 bearing units ---------------------------------------------------------------------

def _type(v: Values) -> str:
    base = str(v.get("unit_type") or "UCP").upper()
    return base.replace("UC", "UEL", 1) if str(v.get("insert") or "UC").upper() == "UEL" else base


def unit_row(v: Values) -> dict | None:
    """The unit for the bore: the named size, else the light (2) series unless series is 3."""
    d = float(v.get("bore_diameter_mm") or 0)
    rows = [r for r in _ok(UNITS) if r["type"] == _type(v) and r["d"] == d]
    if v.get("size"):
        rows = [r for r in rows if r["designation"].split()[-1] == str(v["size"]).split()[-1]]
    else:
        rows = [r for r in rows if r["designation"].split()[-1][0] == str(v.get("series") or "2")]
    return rows[0] if rows else None


def _unit_options(v: Values) -> list[tuple[str, str, bool]]:
    want = float(v.get("bore_diameter_mm") or 25)
    bores = sorted({r["d"] for r in _ok(UNITS) if r["type"] == _type(v)}, key=lambda d: abs(d - want))[:3]
    return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(bores)]


def _unit_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("bore_diameter_mm") or unit_row(v):
        return []
    d = float(v["bore_diameter_mm"])
    if unit_row({**v, "size": None, "series": "3" if str(v.get("series") or "2") == "2" else "2"}):
        return [("series", f"{UNITS} {_type(v)} 的 {v.get('series') or 2} 系列没有 {d:g} mm 孔径", [("3 系列", "3", True), ("2 系列", "2", False)])]
    return [("bore_diameter_mm", f"{UNITS} {_type(v)} 没有 {d:g} mm 的孔径，需取标准孔径", _unit_options(v))]


def _unit(v: Values) -> dict:
    r = unit_row(v)
    if r is None:
        raise ValueError(f"{UNITS} has no {_type(v)} unit for a {v.get('bore_diameter_mm')} mm bore")
    return r


def _boss_radius(D: float) -> float:
    return D / 2 + max(4.0, 0.12 * D)


def _ring_od(d: float, D: float) -> float:
    return d + 0.35 * (D - d)


def _unit_holes(v: Values) -> dict:
    from .engine import HoleSet

    r = _unit(v)
    size, n = bolt_for_hole(r["N_min"]), r["N_min"]
    if r["type"] in ("UCP", "UELP"):
        pts = [((s * r["J"] / 2, 0.0, r["H1_max"]), (0.0, 0.0, -1.0)) for s in (1, -1)]
        return {"bolt_holes": HoleSet(pts, r["H1_max"], size, "clearance", n)}
    t = r["A1_max"]
    corners = [(1, 1), (-1, 1), (-1, -1), (1, -1)] if r["type"] in ("UCFU", "UELFU") else [(1, 0), (-1, 0)]
    pts = [((sx * r["J"] / 2, sy * r["J"] / 2, t), (0.0, 0.0, -1.0)) for sx, sy in corners]
    return {"bolt_holes": HoleSet(pts, t, size, "clearance", n)}


def unit_frames(v: Values):
    from .engine import hole_frames_of

    r = _unit(v)
    if r["type"] in ("UCP", "UELP"):
        c = (0.0, 0.0, r["H"])
        return {"axis": ("axis", [Frame(c, AXIS_Y, PX)]), "bore": ("hole", [Frame(c, AXIS_Y, PX)]),
                "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
                **hole_frames_of(_unit_holes(v))}
    c = (0.0, 0.0, r["A2"])
    return {"axis": ("axis", [Frame(c, UP, PX)]), "bore": ("hole", [Frame(c, UP, PX)]),
            "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            **hole_frames_of(_unit_holes(v))}


def unit_gen(v: Values):
    from build123d import Align, Box, Circle, Cylinder, Keep, Location, Plane, Pos, extrude, make_hull

    from .engine import drill

    r = _unit(v)
    d, D, B, C = r["d"], r["D"], r["B"], r["C"]
    R, ring = _boss_radius(D), _ring_od(d, D) / 2
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    if r["type"] in ("UCP", "UELP"):
        H, A = r["H"], r["A_max"]
        w = min(A, C + 0.25 * D)
        along_y = Location((0, 0, H), (90, 0, 0))  # cylinders along Y, centred on the axis
        body = Box(r["L_max"], A, r["H1_max"], align=mn) + Pos(0, 0, r["H1_max"]) * Box(1.6 * R, w, H - r["H1_max"], align=mn)
        body += along_y * Cylinder(R, w) + along_y * Cylinder(ring, B)
        if R > H:
            body = body.split(Plane.XY, keep=Keep.TOP)
        body -= along_y * Cylinder(d / 2, max(B, A) + 2)
    else:
        z0, A1 = r["A2"], r["A1_max"]
        if r["type"] in ("UCFU", "UELFU"):
            flange = Box(r["L_max"], r["L_max"], A1, align=mn)
        else:
            ends = (r["H_max"] - r["J"]) / 2
            outline = make_hull((Circle(r["L_max"] / 2) + Pos(r["J"] / 2, 0) * Circle(ends) + Pos(-r["J"] / 2, 0) * Circle(ends)).edges())
            flange = extrude(outline, A1)
        body = flange + Cylinder(R, r["A_max"], align=mn) + Pos(0, 0, z0 - B / 2) * Cylinder(ring, B, align=mn)
        body -= Pos(0, 0, min(0.0, z0 - B / 2) - 1) * Cylinder(d / 2, max(r["A_max"], z0 + B / 2) + 2, align=mn)
    for holes in _unit_holes(v).values():
        body = drill(body, holes)
    return body


def unit_bbox(v: Values):
    r = _unit(v)
    R = _boss_radius(r["D"])
    if r["type"] in ("UCP", "UELP"):
        return r["L_max"], max(r["A_max"], r["B"]), r["H"] + R
    top = max(r["A_max"], r["A2"] + r["B"] / 2) - min(0.0, r["A2"] - r["B"] / 2)
    if r["type"] in ("UCFU", "UELFU"):
        return r["L_max"], r["L_max"], top
    return r["H_max"], r["L_max"], top


def unit_looked_up(v: Values) -> list[tuple]:
    r = unit_row(v)
    if r is None:
        return []
    rule = f"{UNITS} {r['designation']}"
    holes = _unit_holes(v)["bolt_holes"]
    out = [("size", "带座轴承", r["designation"], None, rule + ("" if v.get("size") else f" (series {v.get('series') or 2} for the bore)")),
           ("bearing", "外球面轴承", r["bearing"], None, f"{rule}: insert bearing (GB/T 3882)"), ("housing", "轴承座", r["housing"], None, rule),
           ("outer_diameter_mm", "轴承外径 D", r["D"], "mm", rule), ("inner_ring_width_mm", "内圈宽 B", r["B"], "mm", rule),
           ("dynamic_load_kN", "基本额定动载荷 Cr", r["Cr_kN"], "kN", rule),
           ("bolt_spacing_mm", "螺栓孔距 J", r["J"], "mm", rule), ("bolt_hole_mm", "螺栓孔 N", r["N_min"], "mm", rule),
           ("bolt_size", "地脚螺栓", holes.size, None, f"largest first-choice thread through N {r['N_min']:g} with 0.5 mm to spare (simplified: the table prints the hole)")]
    if r["type"] in ("UCP", "UELP"):
        out += [("centre_height_mm", "中心高 H", r["H"], "mm", rule), ("length_mm", "总长 L", r["L_max"], "mm", rule),
                ("base_thickness_mm", "底座厚 H1", r["H1_max"], "mm", rule)]
    else:
        out += [("flange_thickness_mm", "法兰厚 A1", r["A1_max"], "mm", rule), ("centre_offset_mm", "安装面至轴承中心 A2", r["A2"], "mm", rule)]
    return out


# ---- GB/T 7813 SN plummer blocks -----------------------------------------------------------------

def sn_row(v: Values) -> dict | None:
    """The housing for the shaft (adapter sleeve bore d1): the named one, else the 5xx (light) series."""
    d1 = float(v.get("shaft_diameter_mm") or 0)
    rows = [r for r in _ok(SN) if r["d1"] == d1]
    if v.get("size"):
        rows = [r for r in rows if r["designation"].replace(" ", "") == str(v["size"]).upper().replace(" ", "")]
    else:
        rows = [r for r in rows if r["designation"].split()[-1][0] == str(v.get("series") or "5")]
    return rows[0] if rows else None


def _sn(v: Values) -> dict:
    r = sn_row(v)
    if r is None:
        raise ValueError(f"{SN} has no SN housing for a {v.get('shaft_diameter_mm')} mm shaft")
    return r


def _sn_options(v: Values) -> list[tuple[str, str, bool]]:
    want = float(v.get("shaft_diameter_mm") or 30)
    shafts = sorted({r["d1"] for r in _ok(SN)}, key=lambda d: abs(d - want))[:3]
    return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(shafts)]


def _sn_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("shaft_diameter_mm") or sn_row(v):
        return []
    d1 = float(v["shaft_diameter_mm"])
    if v.get("size") and sn_row({**v, "size": None}):
        return [("size", f"{SN} {v['size']} 不配 {d1:g} mm 轴", [(r["designation"], r["designation"], i == 0) for i, r in
                                                                  enumerate(x for x in _ok(SN) if x["d1"] == d1)])]
    return [("shaft_diameter_mm", f"{SN} 没有配 {d1:g} mm 轴的 SN 座，需取标准轴径", _sn_options(v))]


def _sn_holes(v: Values) -> dict:
    from .engine import HoleSet

    r = _sn(v)
    pts = [((s * r["J"] / 2, 0.0, r["H1_max"]), (0.0, 0.0, -1.0)) for s in (1, -1)]
    return {"bolt_holes": HoleSet(pts, r["H1_max"], r["S"], "clearance", r["N1"])}


def sn_frames(v: Values):
    from .engine import hole_frames_of

    r = _sn(v)
    c = (0.0, 0.0, r["H"])
    return {"seat": ("axis", [Frame(c, AXIS_Y, PX)]), "axis": ("axis", [Frame(c, AXIS_Y, PX)]), "bore": ("hole", [Frame(c, AXIS_Y, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            **hole_frames_of(_sn_holes(v))}


def sn_gen(v: Values):
    """Base L x A1 x H1, a boss as wide as the base around the seat (D wide g, centred) and end bores
    of the bearing bore d for the adapter sleeve; the cap joint and seals are not modelled."""
    from build123d import Align, Box, Cylinder, Location, Pos

    from .engine import drill

    r = _sn(v)
    H, A1, R = r["H"], r["A1"], _boss_radius(r["D"])
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    along_y = Location((0, 0, H), (90, 0, 0))
    body = Box(r["L_max"], A1, r["H1_max"], align=mn) + Pos(0, 0, r["H1_max"]) * Box(1.6 * R, A1, H - r["H1_max"], align=mn)
    body += along_y * Cylinder(R, A1)
    body -= along_y * Cylinder(r["D"] / 2, r["g"]) + along_y * Cylinder(r["d"] / 2, A1 + 2)
    for holes in _sn_holes(v).values():
        body = drill(body, holes)
    return body


def sn_bbox(v: Values):
    r = _sn(v)
    return r["L_max"], r["A1"], r["H"] + _boss_radius(r["D"])


def sn_looked_up(v: Values) -> list[tuple]:
    r = sn_row(v)
    if r is None:
        return []
    rule = f"{SN} {r['designation']}"
    return [("size", "轴承座型号", r["designation"], None, rule + ("" if v.get("size") else f" ({v.get('series') or 5}xx series for the shaft)")),
            ("bearing_bore_mm", "轴承内径 d", r["d"], "mm", rule), ("bearing_outer_diameter_mm", "轴承外径 D", r["D"], "mm", rule),
            ("seat_width_mm", "座孔宽 g", r["g"], "mm", rule), ("centre_height_mm", "中心高 H", r["H"], "mm", rule),
            ("length_mm", "总长 L", r["L_max"], "mm", rule), ("bolt_spacing_mm", "螺栓孔距 J", r["J"], "mm", rule),
            ("bolt_size", "地脚螺栓", r["S"], None, rule), ("bearings", "适用轴承", ", ".join(r["bearings"]), None, f"{rule}, with adapter sleeves")]


def seat_check(housing: dict, bearing_values: Values, bearing_designation: str) -> list[str]:
    """Problems with a bearing seated in an SN housing: outside diameter, width and the listed bearings."""
    problems = []
    D, w = bearing_values.get("outer_diameter_mm"), bearing_values.get("width_mm")
    if D is None or abs(float(D) - housing["D"]) > 1e-6:
        problems.append(f"bearing D {D} != seat {housing['D']:g}")
    if w is None or float(w) > housing["g"] + 1e-6:
        problems.append(f"bearing width {w} > seat width g {housing['g']:g}")
    listed = {b.split("+")[0].replace(" ", "") for b in housing["bearings"]}
    if bearing_designation.replace(" ", "") not in listed:
        problems.append(f"{bearing_designation} is not listed for {housing['designation']} ({', '.join(sorted(listed))})")
    return problems


def specs(P, M) -> dict[str, Any]:
    return {
        "bearing_unit": M("Housed insert ball bearing unit (GB/T 7810 UCP / UCFU / UCFLU)", [
            P("bore_diameter_mm", "轴径", required=True, options=_unit_options),
            P("unit_type", "座型", None, "str", default="UCP", choices=UNIT_TYPES),
            P("insert", "轴承固定方式", None, "str", default="UC", choices=("UC", "UEL")),
            P("series", "尺寸系列", None, "str", default="2", choices=("2", "3")), P("size", "带座轴承代号", None, "str")],
            unit_frames, unit_gen, unit_bbox,
            "axis / bore (shaft axis: Y at the centre height for UCP, Z at A2 above the mounting face for flanges; mate coaxial to a shaft), "
            "bottom / mount (z = 0: coincident to the frame or wall), bolt_holes (printed hole N; fasten bolts of the reported bolt_size); "
            "the unit and every dimension come from GB/T 7810 by type and bore",
            holes=_unit_holes, hole_names=("bolt_holes",), conflicts=_unit_conflicts, looked_up=unit_looked_up),
        "plummer_block": M("Split plummer block housing (GB/T 7813 SN)", [
            P("shaft_diameter_mm", "轴径（紧定套内径 d1）", required=True, options=_sn_options),
            P("series", "系列", None, "str", default="5", choices=("5", "6")), P("size", "座型号", None, "str")],
            sn_frames, sn_gen, sn_bbox,
            "seat / axis (bearing centre on the shaft axis along Y at height H: mate the bearing's axis coaxial here), bottom / mount (z = 0), "
            "bolt_holes (printed hole N1; bolts of thread S); every dimension comes from GB/T 7813 by shaft diameter; the bearing "
            "(GB/T 281 or GB/T 288 K, tapered bore) must be one the table lists",
            holes=_sn_holes, hole_names=("bolt_holes",), conflicts=_sn_conflicts, looked_up=sn_looked_up),
    }
