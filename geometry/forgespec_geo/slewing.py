"""JB/T 2300 slewing bearings: single-row four-point contact ball (01 series) and three-row roller
(13 series), gearless, with an external gear on the outer ring or an internal gear on the inner ring.
Every dimension comes from the standards library (tables 8-2-132 and 8-2-133).

Layout: axis along Z. Per the handbook drawings the geared ring (the inner ring when gearless) is the
lower ring, z = 0..H1, mounted on its bottom face; the other ring is z = H - H1..H, mounted on its top
face. The teeth (face width b) end at the lower ring's top, z = H1 - b..H1, and the "pitch" frame sits
at their mid width, so a spur pinion meshes there with the mesh mate.

Simplified, labelled: the rings are plain annuli split at the printed d1 / D3 (01 series) or at
DL -/+ 2 mm (13 series, which prints no split diameters); the raceway, balls or rollers, seals and the
n1 lubrication holes are not modelled. The teeth carry the printed profile shift x with the tip at the
printed De (which includes the tip reduction of note 4); a zero-shift pinion meshes x m further out.
"""

from __future__ import annotations

from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
STD = "JB/T 2300"
SPLIT_13_MM = 2.0
GEAR_PREFIX = {"01": {"none": "010", "external": "011", "internal": "013"}, "13": {"none": "130", "external": "131", "internal": "133"}}


def _ok() -> list[dict]:
    return [r for r in library.rows(STD) if r.get("status") != "unverified"]


def _series(v: Values) -> str:
    return "13" if str(v.get("series") or "01").strip() in ("13", "13 series", "roller") else "01"


def _gear(v: Values) -> str:
    g = str(v.get("gear") or "external").lower()
    return g if g in ("none", "external", "internal") else "external"


def row(v: Values) -> dict | None:
    """The named designation, else the first printed row for the series, DL, gear and (if given) module."""
    code = str(v.get("designation") or "").replace(" ", "")
    if code:
        return next((r for r in _ok() if r["designation"] == code), None)
    dl, m = float(v.get("raceway_diameter_mm") or 0), v.get("module_mm")
    return next((r for r in _ok() if r["series"] == _series(v) and r["gear"] == _gear(v) and r["DL"] == dl
                 and (m in (None, "") or r["gear"] == "none" or r["m"] == float(m))), None)


def _row(v: Values) -> dict:
    r = row(v)
    if r is None:
        raise ValueError(f"{STD} has no slewing bearing {v.get('designation') or v.get('raceway_diameter_mm')}")
    return r


def _dl_options(v: Values) -> list[tuple[str, str, bool]]:
    want = float(v.get("raceway_diameter_mm") or 1000)
    dls = sorted({r["DL"] for r in _ok() if r["series"] == _series(v)}, key=lambda d: abs(d - want))[:3]
    return [(f"DL {d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(dls)]


def _designation_options(v: Values) -> list[tuple[str, str, bool]]:
    code = str(v.get("designation") or "")
    try:
        want = float(code.split(".")[-1])
    except ValueError:
        want = 1000.0
    prefix = code.split(".")[0] if code.count(".") == 2 else GEAR_PREFIX[_series(v)][_gear(v)]
    rows = sorted((r for r in _ok() if r["designation"].startswith(prefix + ".")), key=lambda r: abs(r["DL"] - want))[:3] \
        or sorted(_ok(), key=lambda r: abs(r["DL"] - want))[:3]
    return [(f"{r['designation']} (D {r['D']:g}, d {r['d']:g}, H {r['H']:g})", r["designation"], i == 0) for i, r in enumerate(rows)]


def _conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("designation"):
        return [] if row(v) else [("designation", f"{STD} 没有型号 {v['designation']} 的回转支承，需取标准型号", _designation_options(v))]
    if not v.get("raceway_diameter_mm") or row(v):
        return []
    base = {**v, "module_mm": None}
    if row(base) is None:
        return [("raceway_diameter_mm", f"{STD} {_series(v)} 系列没有滚道中心径 DL {float(v['raceway_diameter_mm']):g} mm，需取标准值", _dl_options(v))]
    ms = sorted({r["m"] for r in _ok() if r["series"] == _series(v) and r["gear"] == _gear(v) and r["DL"] == float(v["raceway_diameter_mm"])})
    return [("module_mm", f"{STD} DL {float(v['raceway_diameter_mm']):g} 的{'外' if _gear(v) == 'external' else '内'}齿回转支承模数只有 "
             + "、".join(f"{m:g}" for m in ms) + " mm", [(f"m{m:g}", f"{m:g}", i == 0) for i, m in enumerate(ms)])]


def _split(r: dict) -> tuple[float, float]:
    """(outer ring bore, inner ring outside diameter)."""
    if r["D3"] and r["d1"]:
        return r["D3"], r["d1"]
    return r["DL"] + SPLIT_13_MM, r["DL"] - SPLIT_13_MM


def _z(r: dict) -> dict[str, tuple[float, float]]:
    """z ranges of the outer and inner ring: the geared ring (inner when gearless) is the lower one."""
    low, high = (0.0, r["H1"]), (r["H"] - r["H1"], r["H"])
    return {"outer": low, "inner": high} if r["gear"] == "external" else {"outer": high, "inner": low}


def _holes(v: Values) -> dict:
    import math

    from .engine import HoleSet

    r = _row(v)
    zs, out = _z(r), {}
    for ring, circle in (("outer", r["D1"]), ("inner", r["D2"])):
        z0, z1 = zs[ring]
        top = z0 > 0  # the upper ring mounts on its top face, the lower one on its bottom face
        pts = []
        for k in range(int(r["n"])):
            a = 2 * math.pi * (k + 0.5) / r["n"]
            pts.append(((circle / 2 * math.cos(a), circle / 2 * math.sin(a), z1 if top else z0), (0.0, 0.0, -1.0 if top else 1.0)))
        out[f"{ring}_bolt_holes"] = HoleSet(pts, r["H1"], r["bolt_size"], "clearance", r["hole_d"])
    return out


def frames(v: Values):
    from .engine import hole_frames_of

    r = _row(v)
    out = {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
           "top": ("plane", [Frame((0, 0, r["H"]), UP, PX)]), **hole_frames_of(_holes(v))}
    zs = _z(r)
    for ring in ("outer", "inner"):
        z0, z1 = zs[ring]
        out[f"{ring}_mount"] = ("plane", [Frame((0, 0, z1), UP, PX)] if z0 > 0 else [Frame((0, 0, 0), DOWN, PX)])
    if r["gear"] != "none":
        out["pitch"] = ("axis", [Frame((0, 0, r["H1"] - r["b"] / 2), UP, PX)])
    return out


def _involute_gear(m: float, z: int, x: float, ra: float, rf: float, b: float):
    """External involute gear of width b centred at z = 0 with a tooth on +X: pitch tooth thickness
    m(pi/2 + 2x tan a), tip radius ra, root radius rf. Workaround: bd_warehouse returns invalid solids
    above about 100 teeth, so the profile is sampled here as a polygon (flanks of 8 straight segments,
    straight root lands)."""
    import math

    from build123d import Plane, Polygon, extrude

    from .gears import PRESSURE_ANGLE

    al = math.radians(PRESSURE_ANGLE)
    rp, rb = m * z / 2, m * z / 2 * math.cos(al)
    inv = lambda a: math.tan(a) - a  # noqa: E731 - local formula
    half = m * (math.pi / 2 + 2 * x * math.tan(al)) / (2 * rp) + inv(al)
    r0 = max(rb, rf)
    flank = [r0 + (ra - r0) * k / 8 for k in range(9)]
    pts = []
    for t in range(z):
        c = 2 * math.pi * t / z
        side = [(r, half - inv(math.acos(min(1.0, rb / r)))) for r in flank]
        prof = [(rf, side[0][1])] * (rf < r0) + side
        for r, a in prof:
            pts.append((r * math.cos(c - a), r * math.sin(c - a)))
        for r, a in reversed(prof):
            pts.append((r * math.cos(c + a), r * math.sin(c + a)))
    return extrude(Plane.XY.offset(-b / 2) * Polygon(*pts, align=None), b)


def _teeth(r: dict):
    """Gear rim of width b centred at z = 0. External: the outer ring's teeth (tip De, profile shift x);
    internal: a gear of the inner ring's tooth spaces (tip at the ring's root, root at De) to cut from a
    cylinder, its tooth thickness the ring's space width."""
    m, z, x, b = r["m"], int(r["z"]), r["x"], r["b"]
    if r["gear"] == "external":
        return _involute_gear(m, z, x, r["De"] / 2, m * z / 2 - (1.25 - x) * m, b)
    return _involute_gear(m, z, x, m * z / 2 + (1.25 + x) * m, r["De"] / 2, b + 2)


def gen(v: Values):
    from build123d import Align, Cylinder, Pos

    r = _row(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    outer_bore, inner_od = _split(r)
    zs = _z(r)

    def ring(od, bore, z0, z1):
        return Pos(0, 0, z0) * (Cylinder(od / 2, z1 - z0, align=mn) - Cylinder(bore / 2, z1 - z0, align=mn))

    outer = ring(r["D"], outer_bore, *zs["outer"])
    inner = ring(inner_od, r["d"], *zs["inner"])
    mid = Pos(0, 0, r["H1"] - r["b"] / 2)
    if r["gear"] == "external":
        outer += mid * (_teeth(r) - Cylinder(outer_bore / 2, r["b"] + 2))
    elif r["gear"] == "internal":
        inner += mid * (Cylinder(inner_od / 2, r["b"]) - _teeth(r))
    from .engine import drill

    holes = _holes(v)
    outer = drill(outer, holes["outer_bolt_holes"])
    inner = drill(inner, holes["inner_bolt_holes"])
    return outer + inner


def bbox(v: Values):
    r = _row(v)
    od = r["De"] if r["gear"] == "external" else r["D"]
    return (None, None, r["H"]) if r["gear"] == "external" else (od, od, r["H"])


def problems(v: Values) -> list[str]:
    """Self-checks: each bolt circle lies inside its ring with the hole clear of both walls, the rings
    are split between d and D around the raceway DL, and the gear is the standard's x = +0.5 gear with
    the tip reduction of note 4 on the right ring (external outside D, internal inside d)."""
    r = _row(v)
    outer_bore, inner_od = _split(r)
    out = []
    if not (outer_bore + r["hole_d"] < r["D1"] < r["D"] - r["hole_d"]):
        out.append(f"outer ring bolt circle Ø{r['D1']:g} with Ø{r['hole_d']:g} holes does not fit between Ø{outer_bore:g} and Ø{r['D']:g}")
    if not (r["d"] + r["hole_d"] < r["D2"] < inner_od - r["hole_d"]):
        out.append(f"inner ring bolt circle Ø{r['D2']:g} with Ø{r['hole_d']:g} holes does not fit between Ø{r['d']:g} and Ø{inner_od:g}")
    if not (r["d"] < inner_od < r["DL"] < outer_bore < r["D"]):
        out.append(f"rings are not split around the raceway DL {r['DL']:g}")
    if r["gear"] == "external" and not (abs(r["De"] - r["m"] * (r["z"] + 2 * (1 + r["x"] - 0.1))) < 0.01 and r["De"] > r["D"]):
        out.append(f"external gear De {r['De']:g} is not m(z + 2 + 2x - 0.2) outside D {r['D']:g}")
    if r["gear"] == "internal" and not (abs(r["De"] - r["m"] * (r["z"] - 2 * (1 - r["x"] - 0.2))) < 0.01 and r["De"] < r["d"]):
        out.append(f"internal gear De {r['De']:g} is not m(z - 2 + 2x + 0.4) inside d {r['d']:g}")
    return out


def summary(v: Values) -> str:
    r = _row(v)
    gear = "" if r["gear"] == "none" else f", {r['gear']} gear m{r['m']:g} z{int(r['z'])} De {r['De']:g} x +{r['x']:g}"
    return (f"{r['designation']}: outer ring {int(r['n'])} x {r['bolt_size']} (Ø{r['hole_d']:g}) on Ø{r['D1']:g}, "
            f"inner ring {int(r['n'])} x {r['bolt_size']} on Ø{r['D2']:g}{gear}")


def gear_view(v: Values) -> tuple[str, Values] | None:
    """The slewing ring's gear as a spur or internal gear (module, teeth, face width) with its profile
    shift x m, which moves a zero-shift pinion out by x m."""
    r = row(v)
    if r is None or r["gear"] == "none":
        return None
    fam = "spur_gear" if r["gear"] == "external" else "internal_gear"
    return fam, {"module_mm": r["m"], "teeth": int(r["z"]), "face_width_mm": r["b"], "profile_shift_mm": r["x"] * r["m"]}


def looked_up(v: Values) -> list[tuple]:
    r = row(v)
    if r is None:
        return []
    rule = f"{STD} {r['designation']}"
    out = [("designation", "型号", r["designation"], None, rule), ("raceway_diameter_mm", "滚道中心径 DL", r["DL"], "mm", rule),
           ("outer_diameter_mm", "外径 D", r["D"], "mm", rule), ("inner_diameter_mm", "内径 d", r["d"], "mm", rule),
           ("height_mm", "高 H", r["H"], "mm", rule), ("outer_bolt_circle_mm", "外圈安装孔分布圆 D1", r["D1"], "mm", rule),
           ("inner_bolt_circle_mm", "内圈安装孔分布圆 D2", r["D2"], "mm", rule), ("bolt_count", "每圈安装孔数 n", int(r["n"]), None, rule),
           ("bolt_hole_mm", "安装孔径 φ", r["hole_d"], "mm", rule), ("bolt_size", "安装螺栓", r["bolt_size"], None, rule),
           ("mass_kg", "参考质量", r["mass_kg"], "kg", rule)]
    if r["gear"] != "none":
        out += [("module_mm", "模数 m", r["m"], "mm", rule), ("teeth", "齿数 z", int(r["z"]), None, rule),
                ("tip_diameter_mm", "齿顶圆 De", r["De"], "mm", rule), ("face_width_mm", "齿宽 b", r["b"], "mm", rule),
                ("profile_shift", "变位系数 x", r["x"], None, rule), ("tangential_force_kN", "齿轮圆周力 T（调质）", r["T_1e4N"] * 10, "kN", rule)]
    return out


def specs(P, M) -> dict[str, Any]:
    return {
        "slewing_bearing": M("Slewing bearing (JB/T 2300, 01 single-row ball / 13 three-row roller)", [
            P("designation", "型号", None, "str", options=_designation_options), P("raceway_diameter_mm", "滚道中心径 DL", options=_dl_options),
            P("series", "系列", None, "str", default="01", choices=("01", "13")),
            P("gear", "齿式", None, "str", default="external", choices=("none", "external", "internal")), P("module_mm", "模数")],
            frames, gen, bbox,
            "axis (Z), bottom / top; outer_mount and inner_mount (each ring's mounting face: the geared ring is the lower one), "
            "outer_bolt_holes and inner_bolt_holes (n x φ on D1 and D2, bolts of the reported bolt_size), pitch (gear mid width: mesh a spur pinion here); "
            "every dimension from JB/T 2300 by designation or by series, DL, gear and module",
            holes=_holes, hole_names=("outer_bolt_holes", "inner_bolt_holes"), conflicts=_conflicts, looked_up=looked_up),
    }
