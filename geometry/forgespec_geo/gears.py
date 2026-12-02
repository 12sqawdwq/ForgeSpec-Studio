"""Gear part families and the mesh mate that places one gear against another.

Tooth geometry comes from bd_warehouse (involute spur, helical, rack, worm and worm wheel); the
module series comes from GB/T 1357 in the standards library. A mesh mate needs no offsets from the
model: its centre distance follows from the two pitch diameters, so a pair meshes by construction.
"""

from __future__ import annotations

import math
from typing import Any

from . import keyways, library
from .mechanisms import DOWN, PX, UP, Frame, val

Values = dict[str, Any]
PRESSURE_ANGLE = 20.0  # GB/T 1356 basic rack
ADDENDUM, DEDENDUM = 1.0, 1.25  # GB/T 1356, in modules
# Workaround: worm thread phase against a bd_warehouse worm wheel, by number of starts, measured by
# sweeping the worm's rotation for the least interference (m2-m4, q 10-12, 30-41 teeth). bd_warehouse
# does not expose the phase; other start counts use the single-start value and the interference
# check reports a misfit.
WORM_PHASE_DEG = {1: 40.0, 2: 135.0}
GEAR_FAMILIES = ("spur_gear", "internal_gear", "rack", "worm", "worm_wheel", "bevel_gear")


def module_options(v: Values) -> list[tuple[str, str, bool]]:
    """First-series modules of GB/T 1357 near the given one (or 2 mm), the nearest recommended."""
    series = [r["module"] for r in library.rows("GB/T 1357") if r["series"] == "I"]
    want = float(v.get("module_mm") or 2)
    near = sorted(series, key=lambda m: abs(m - want))[:3]
    return [(f"m{m:g}", f"{m:g}", i == 0) for i, m in enumerate(sorted(near, key=lambda m: abs(m - want)))]


def _m(v: Values) -> float:
    return float(v["module_mm"])


def _helix(v: Values) -> float:
    return float(v.get("helix_angle_deg") or 0)


def pitch_diameter(family: str, v: Values) -> float:
    """Reference (pitch) diameter; helical gears use the transverse module m_n / cos(beta)."""
    if family == "worm":
        return _m(v) * float(v.get("diameter_factor") or 10)
    if family == "rack":
        return 0.0
    if family == "bevel_gear":
        return _m(v) * int(v["teeth"])  # at the large end
    return _m(v) * int(v["teeth"]) / math.cos(math.radians(_helix(v)))


def _filleted(make, m: float):
    """Build a bd_warehouse gear with a 0.25 m root fillet. Fallback, disclosed: bd_warehouse's 2D
    fillet fails for some tooth counts; retry with 0.1 m, then with no fillet."""
    for r in (0.25 * m, 0.1 * m, None):
        try:
            return make(r)
        except ValueError:
            if r is None:
                raise
    raise AssertionError("unreachable")


def _bore(v: Values, fallback: float) -> float:
    return val(v, "bore_diameter_mm", fallback)


# ---- spur and helical ----------------------------------------------------------------------

def spur_frames(v: Values):
    b = float(v["face_width_mm"])
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "bore": ("hole", [Frame((0, 0, 0), UP, PX)]),
        "pitch": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, -b / 2), DOWN, PX)]),
        "top": ("plane", [Frame((0, 0, b / 2), UP, PX)]),
    }


def spur_gen(v: Values):
    from bd_warehouse.gear import HelicalGear, SpurGear
    from build123d import Cylinder

    z, b, beta = int(v["teeth"]), float(v["face_width_mm"]), _helix(v)
    if beta:
        hand = -1 if v.get("hand") == "left" else 1
        body = _filleted(lambda r: HelicalGear(_m(v), z, PRESSURE_ANGLE, hand * beta, b, root_fillet=r), _m(v))
    else:
        body = _filleted(lambda r: SpurGear(_m(v), z, PRESSURE_ANGLE, b, root_fillet=r), _m(v))
    bore = _bore(v, 0.3 * pitch_diameter("spur_gear", v))
    body -= Cylinder(bore / 2, b)
    return keyways.cut(body, bore, -b / 2, b) if v.get("keyway") == keyways.STANDARD else body


def spur_bbox(v: Values):
    # Only the face width: whether a tooth tip lies on each axis depends on the tooth count, so the
    # box across the teeth is up to a land width short of the tip diameter.
    return None, None, float(v["face_width_mm"])


# ---- internal (ring) gear --------------------------------------------------------------------

def internal_gen(v: Values):
    from bd_warehouse.gear import SpurGear
    from build123d import Cylinder

    m, z, b = _m(v), int(v["teeth"]), float(v["face_width_mm"])
    # The tooth space of a ring gear is an external gear with addendum and dedendum swapped.
    space = SpurGear(m, z, PRESSURE_ANGLE, b, addendum=DEDENDUM * m, dedendum=ADDENDUM * m)
    return Cylinder(internal_od(v) / 2, b) - space


def internal_od(v: Values) -> float:
    return val(v, "outer_diameter_mm", _m(v) * int(v["teeth"]) + 2 * DEDENDUM * _m(v) + 6 * _m(v))


def internal_bbox(v: Values):
    return internal_od(v), internal_od(v), float(v["face_width_mm"])


# ---- rack -----------------------------------------------------------------------------------

def rack_length(v: Values) -> float:
    return math.pi * _m(v) * int(v["teeth"])


def rack_frames(v: Values):
    # Pitch line along local X at y = 0, teeth pointing +Y; the face width runs along Z.
    length, b = rack_length(v), float(v["face_width_mm"])
    h = val(v, "height_mm", 3 * _m(v))
    from .engine import hole_frames_of

    return {
        "pitch": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "bottom": ("plane", [Frame((length / 2, -(h - ADDENDUM * _m(v)), 0), (0, -1, 0), PX)]),
        "top": ("plane", [Frame((length / 2, 0, b / 2), UP, PX)]),
        **hole_frames_of(rack_holes(v)),
    }


RACK_HOLE_DEPTH_D = 1.5  # thread engagement of a tapped hole in steel, in screw diameters


def _rack_h(v: Values) -> float:
    return val(v, "height_mm", 3 * _m(v))


def _rack_screw_d(v: Values) -> float | None:
    from . import standards as S

    t = S.thread(str(v.get("screw_size") or "")) if v.get("screw_size") else None
    return t["d"] if t else None


def rack_holes(v: Values) -> dict:
    """Tapped holes in the bottom face for screws from below (screw_size), on the centre line of the
    face width, hole_spacing_mm apart and centred on the length. Their thread and depth come from
    GB/T 196 (1.5 d engagement); the spacing is the user's (no handbook table gives one)."""
    from .engine import HoleSet

    d = _rack_screw_d(v)
    if d is None:
        return {}
    length, step = rack_length(v), val(v, "hole_spacing_mm", 100)
    n = max(2, int((length - 2 * d) // step) + 1)
    bottom = -(_rack_h(v) - ADDENDUM * _m(v))
    pts = [((length / 2 + (k - (n - 1) / 2) * step, bottom, 0.0), (0.0, 1.0, 0.0)) for k in range(n)]
    return {"holes": HoleSet(pts, RACK_HOLE_DEPTH_D * d, str(v["screw_size"]), "tapped")}


def rack_conflicts(v: Values) -> list[tuple[str, str, list]]:
    """Screw thread outside GB/T 196 first choice, a rack too low for the tapped holes under the tooth
    roots, or holes that do not fit the length."""
    from . import standards as S

    if not v.get("screw_size") or not v.get("module_mm") or not v.get("teeth"):
        return []
    d = _rack_screw_d(v)
    if d is None:
        return [("screw_size", f"GB/T 196 没有螺纹 {v['screw_size']}，需取标准规格", [(f"M{x}", f"M{x}", i == 0) for i, x in enumerate((6, 8, 5))])]
    out = []
    need = (ADDENDUM + DEDENDUM) * _m(v) + RACK_HOLE_DEPTH_D * d + 0.5 * d
    if _rack_h(v) < need:
        h = 5 * math.ceil(need / 5)
        out.append(("height_mm", f"齿条高 {S.fmt(_rack_h(v))} mm 放不下 {v['screw_size']} 螺孔（齿根下需 {S.fmt(RACK_HOLE_DEPTH_D * d + 0.5 * d)} mm）",
                    [(f"{h} mm", f"{h}", True)]))
    if rack_length(v) < val(v, "hole_spacing_mm", 100) + 2 * d:
        out.append(("hole_spacing_mm", f"齿条长 {S.fmt(round(rack_length(v), 1))} mm 放不下间距 {S.fmt(val(v, 'hole_spacing_mm', 100))} mm 的两个螺孔",
                    [(f"{x} mm", f"{x}", i == 0) for i, x in enumerate(x for x in (50, 25) if x + 2 * d <= rack_length(v))]))
    return out


def rack_looked_up(v: Values) -> list[tuple]:
    holes = rack_holes(v).get("holes") if v.get("module_mm") and v.get("teeth") else None
    if holes is None:
        return []
    return [("hole_count", "螺孔数", len(holes.pts), None, f"rack length {rack_length(v):.1f} mm / hole_spacing_mm"),
            ("hole_depth_mm", "螺孔深", RACK_HOLE_DEPTH_D * _rack_screw_d(v), "mm", "GB/T 196 thread, 1.5 d engagement")]


def rack_gen(v: Values):
    from bd_warehouse.gear import RackGear
    from build123d import Align, Location

    m, b = _m(v), float(v["face_width_mm"])
    h = val(v, "height_mm", 3 * m)
    rack = RackGear(m, int(v["teeth"]), PRESSURE_ANGLE, b, base_height=h - (ADDENDUM + DEDENDUM) * m,
                    align=(Align.MIN, Align.CENTER, Align.MAX))
    # bd_warehouse points the teeth along +Z with tips at z = 0 and the face width along Y; turn
    # the teeth to +Y and put the pitch line (one addendum below the tips) at y = 0.
    body = Location((0, ADDENDUM * m, 0)) * Location((0, 0, 0), (-90, 0, 0)) * rack
    from .engine import drill

    for holes in rack_holes(v).values():
        body = drill(body, holes)
    return body


def rack_bbox(v: Values):
    return rack_length(v), val(v, "height_mm", 3 * _m(v)), float(v["face_width_mm"])


# ---- worm and worm wheel ---------------------------------------------------------------------

def worm_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "pitch": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "bore": ("hole", [Frame((0, 0, 0), UP, PX)])}


def worm_gen(v: Values):
    from bd_warehouse.gear import Worm
    from build123d import Cylinder

    worm = Worm(_m(v), int(v.get("starts") or 1), float(v.get("diameter_factor") or 10), float(v["length_mm"]),
                hand=v.get("hand") or "right")
    shaft = val(v, "shaft_diameter_mm", 0)
    return worm + Cylinder(shaft / 2, val(v, "shaft_length_mm", float(v["length_mm"]) + 4 * shaft)) if shaft else worm


def worm_bbox(v: Values):
    length = float(v["length_mm"])
    shaft = val(v, "shaft_diameter_mm", 0)
    return None, None, max(length, val(v, "shaft_length_mm", length + 4 * shaft)) if shaft else length


def wheel_gen(v: Values):
    from bd_warehouse.gear import WormWheel
    from build123d import Cylinder

    b = float(v["face_width_mm"])
    wheel = WormWheel(_m(v), int(v["teeth"]), b, starts=int(v.get("starts") or 1),
                      diametral_quotient=float(v.get("diameter_factor") or 10), hand=v.get("hand") or "right")
    bore = _bore(v, 0.3 * pitch_diameter("worm_wheel", v))
    body = wheel - Cylinder(bore / 2, 2 * b)
    return keyways.cut(body, bore, -b, 2 * b) if v.get("keyway") == keyways.STANDARD else body


# ---- straight bevel --------------------------------------------------------------------------

def cone_angle(v: Values) -> float:
    """Pitch cone angle of this gear against its mate (shaft angle 90 deg): tan d = z / z_mate."""
    return math.degrees(math.atan2(int(v["teeth"]), int(v.get("mate_teeth") or v["teeth"])))


def bevel_frames(v: Values):
    # Axis along local Z, large end at z = 0, apex on the axis at z = cone distance * cos(delta).
    r = pitch_diameter("bevel_gear", v) / 2
    apex = r / math.tan(math.radians(cone_angle(v)))
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "bore": ("hole", [Frame((0, 0, 0), UP, PX)]),
        "pitch": ("axis", [Frame((0, 0, apex), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
    }


def bevel_form() -> dict:
    """GB/T 12369 basic tooth form (alpha, ha*, c*) from the standards library."""
    return library.rows("GB/T 12369")[0]


def bevel_module_conflicts(v: Values) -> list[tuple[str, str, list]]:
    mods = [r["module"] for r in library.rows("GB/T 12368")]
    if not v.get("module_mm") or float(v["module_mm"]) in mods:
        return []
    want = float(v["module_mm"])
    near = sorted(mods, key=lambda m: abs(m - want))[:3]
    return [("module_mm", f"GB/T 12368 锥齿轮大端模数系列没有 {want:g} mm", [(f"m{m:g}", f"{m:g}", i == 0) for i, m in enumerate(near)])]


def _virtual_tooth(m: float, zv: float, ha: float, hf: float, alpha: float) -> list[tuple[float, float]]:
    """One tooth of the virtual spur gear (Tredgold): (u, w) with u radial from the pitch circle and w
    across, the tooth centred on w = 0, closed by a chord below the root so it sinks into the blank."""
    al = math.radians(alpha)
    rv, rb = m * zv / 2, m * zv / 2 * math.cos(al)
    inv = lambda a: math.tan(a) - a  # noqa: E731 - local formula
    half = math.pi / (2 * zv) + inv(al)
    rf, ra = rv - hf, rv + ha
    r0 = max(rb, rf)
    side = [(r, half - inv(math.acos(min(1.0, rb / r)))) for r in (r0 + (ra - r0) * k / 8 for k in range(9))]
    if rf < r0:
        side.insert(0, (rf, side[0][1]))
    right = [(r * math.cos(a) - rv, -r * math.sin(a)) for r, a in side]
    sink = -hf - 0.5 * m
    return [(sink, right[0][1]), *right, *[(u, -w) for u, w in reversed(right)], (sink, -right[0][1])]


def bevel_gen(v: Values):
    """Straight bevel gear with the back-cone tooth form: each tooth is the GB/T 12369 involute tooth of
    the virtual spur gear (z / cos delta teeth, Tredgold) drawn in the plane that touches the back cone
    along the tooth's centre line at the large end, ruled straight to the same section scaled toward
    the apex at the small end, on a blank bounded by the root cone."""
    from build123d import Align, Cylinder, Location, Plane, Polygon, Rot, Solid, Wire, revolve

    f = bevel_form()
    m, z = _m(v), int(v["teeth"])
    delta = math.radians(cone_angle(v))
    r = m * z / 2
    cone = r / math.sin(delta)  # outer cone distance
    apex = cone * math.cos(delta)
    b = min(float(v["face_width_mm"]), cone / 3)
    k = (cone - b) / cone
    ha, hf = f["ha_star"] * m, (f["ha_star"] + f["c_star"]) * m
    cd, sd = math.cos(delta), math.sin(delta)

    def section(scale: float) -> Wire:
        pts = []
        for u, w in _virtual_tooth(m, z / cd, ha, hf, f["alpha_deg"]):
            x, y, zz = r + u * cd, w, u * sd
            pts.append((scale * x, scale * y, apex - scale * (apex - zz)))
        return Wire.make_polygon(pts, close=True)

    tooth = Solid.make_loft([section(1.0), section(k)], ruled=True)
    root = [(r - hf * cd, -hf * sd), (k * (r - hf * cd), apex - k * (apex + hf * sd))]
    blank = revolve(Plane.XZ * Polygon((0, root[0][1]), root[0], root[1], (0, root[1][1]), align=None))
    body = blank.fuse(*[Rot(0, 0, 360 * t / z) * tooth for t in range(z)]).clean()
    return body - Location((0, 0, -b)) * Cylinder(_bore(v, 0.3 * 2 * r) / 2, 4 * b + apex, align=(Align.CENTER, Align.CENTER, Align.MIN))


def bevel_bbox(v: Values):
    return None, None, None  # see spur_bbox; the height follows from the cone


def specs(P, M) -> dict[str, Any]:
    common = [P("module_mm", "模数", required=True, options=module_options), P("teeth", "齿数", None, "int", required=True)]
    bore = P("bore_diameter_mm", "轴孔直径")
    keyway = P("keyway", "Hub keyway", None, "str", default="none", choices=keyways.CHOICES)
    return {
        "spur_gear": M("Spur or helical gear (GB/T 1356 basic rack)", [
            *common, P("face_width_mm", "齿宽", required=True), P("helix_angle_deg", "螺旋角", "deg", default=0),
            P("hand", "旋向", None, "str", default="right", choices=("right", "left")), bore, keyway],
            spur_frames, spur_gen, spur_bbox,
            "axis / pitch (centre, mesh another gear here), bore, top, bottom; helix_angle > 0 makes it helical, mating pair opposite hand"),
        "internal_gear": M("Internal (ring) gear", [
            *common, P("face_width_mm", "齿宽", required=True), P("outer_diameter_mm", "外径")],
            spur_frames, internal_gen, internal_bbox, "axis / pitch (centre): mesh planets or a pinion inside it"),
        "rack": M("Gear rack", [
            *common, P("face_width_mm", "齿宽", required=True), P("height_mm", "齿条高度"),
            P("screw_size", "固定螺钉", None, "str"), P("hole_spacing_mm", "螺孔间距", "mm", default=100)],
            rack_frames, rack_gen, rack_bbox,
            "pitch (pitch line along X from the left end), bottom (mounting face), top; with screw_size: holes (tapped GB/T 196, "
            "1.5 d deep, in the bottom face every hole_spacing_mm): fasten screws from below",
            holes=rack_holes, hole_names=("holes",), conflicts=rack_conflicts, looked_up=rack_looked_up),
        "worm": M("Cylindrical worm (ZI)", [
            P("module_mm", "模数", required=True, options=module_options), P("starts", "头数", None, "int", default=1),
            P("diameter_factor", "直径系数 q", None, default=10), P("length_mm", "螺纹长度", required=True),
            P("hand", "旋向", None, "str", default="right", choices=("right", "left")), P("shaft_diameter_mm", "轴径"),
            P("shaft_length_mm", "Overall shaft length")],
            worm_frames, worm_gen, worm_bbox, "axis / pitch (centre, along the worm): mesh a worm_wheel here"),
        "worm_wheel": M("Worm wheel", [
            *common, P("face_width_mm", "齿宽", required=True), P("starts", "蜗杆头数", None, "int", default=1),
            P("diameter_factor", "蜗杆直径系数 q", None, default=10),
            P("hand", "旋向", None, "str", default="right", choices=("right", "left")), bore, keyway],
            spur_frames, wheel_gen, spur_bbox, "axis / pitch (centre), bore, top, bottom"),
        "bevel_gear": M("Straight bevel gear (shaft angle 90 deg)", [
            *common, P("face_width_mm", "齿宽", required=True), P("mate_teeth", "配对齿轮齿数", None, "int", required=True), bore],
            bevel_frames, bevel_gen, bevel_bbox,
            "axis (large end centre), pitch (cone apex): mesh the mating bevel gear here; GB/T 12368 module, GB/T 12369 back-cone tooth form",
            conflicts=bevel_module_conflicts),
    }


# ---- mesh mate -------------------------------------------------------------------------------

def min_backlash(module: float, centre_distance: float) -> float:
    """Minimum normal backlash of ISO/TR 10064-2 (GB/Z 18620.2): j_bn,min = 2/3 (0.06 + 0.0005 a + 0.03 m) mm.
    Gears are placed at the nominal centre distance with nominal teeth; this backlash comes from the
    tooth thickness allowance on the drawing, so a planet meshes its sun and its ring at once."""
    return 2 / 3 * (0.06 + 0.0005 * abs(centre_distance) + 0.03 * module)


def as_gear(family: str, v: Values) -> tuple[str, Values]:
    """A slewing bearing meshes as the spur or internal gear on its ring (JB/T 2300 table values)."""
    if family == "slewing_bearing":
        from .slewing import gear_view

        return gear_view(v) or (family, v)
    return family, v


def mesh_joint(placed_family: str, pv: Values, free_family: str, fv: Values, angle: float):
    """Location of the free gear's pitch frame relative to the placed gear's pitch frame.
    `angle` turns the free gear's position about the placed gear's axis."""
    from build123d import Location

    (placed_family, pv), (free_family, fv) = as_gear(placed_family, pv), as_gear(free_family, fv)
    # A profile-shifted gear (slewing ring, x m) moves a zero-shift mate out by x m; the pair then has
    # the backlash of a generating rack pulled out by the shift.
    shift = float(pv.get("profile_shift_mm") or 0) + float(fv.get("profile_shift_mm") or 0)
    # Phase: bd_warehouse gears have a tooth centred on local +X, and a ring gear a tooth space
    # there; a rack has tooth spaces at x = k * pi * m from its left end.
    # Turning the free gear's position by `angle` also turns which part of the placed gear faces
    # it; the free gear spins by angle * z_placed / z_free to stay in phase (backward for an
    # external pair, forward for an internal one).
    turn = Location((0, 0, 0), (0, 0, angle))
    rp, rf = pitch_diameter(placed_family, pv) / 2, pitch_diameter(free_family, fv) / 2
    zf = int(fv.get("teeth") or 1)
    ratio = int(pv.get("teeth") or 1) / zf
    half_tooth = 180.0 / zf  # a tooth of one gear faces a tooth space of the other
    if placed_family == "bevel_gear" and free_family == "bevel_gear":
        # Apexes coincide and the axes cross at 90 deg; the free gear's large end lies on +X.
        return turn * Location((0, 0, 0), (0, -90, 0)) * Location((0, 0, 0), (0, 0, half_tooth))
    if {placed_family, free_family} == {"worm", "worm_wheel"}:
        # Axes cross at 90 deg; the worm lies across the wheel's face, its thread turned to fit the
        # wheel tooth on +X.
        worm, wheel = (fv, pv) if free_family == "worm" else (pv, fv)
        starts = int(worm.get("starts") or 1)
        # Moving the worm by `angle` around the wheel: the worm spins by angle * z / starts to keep
        # its thread on the wheel tooth that now faces it. With the worm placed first, `angle` is
        # ignored: put the wheel first to choose the worm's side.
        if placed_family == "worm":
            angle, turn = 0.0, Location()
        spin = WORM_PHASE_DEG.get(starts, 40) - angle * int(wheel["teeth"]) / starts
        wheel_to_worm = turn * Location((rp + rf, 0, 0)) * Location((0, 0, 0), (90, 0, 0)) \
            * Location((0, 0, 0), (0, 0, spin))
        return wheel_to_worm if placed_family == "worm_wheel" else wheel_to_worm.inverse()
    if placed_family == "rack":
        pitch = math.pi * _m(pv)
        pz = 360.0 / zf  # turn the gear so a tooth points down (-Y) into the space under its centre
        return Location(((int(pv["teeth"]) // 2) * pitch, rf, 0)) * Location((0, 0, 0), (0, 0, 270 - round(270 / pz) * pz))
    if free_family == "rack":
        pitch, pz = math.pi * _m(fv), 360.0 / int(pv["teeth"])
        s = (math.ceil(270 / pz) * pz - 270) * math.pi / 180 * rp  # pitch-line position of the tooth nearest -Y
        return Location((s - (int(fv["teeth"]) // 2) * pitch, -rp, 0))
    if "internal_gear" in (placed_family, free_family):
        # Pinion inside the ring: the ring's tooth space on +X takes the pinion's tooth on +X.
        return turn * Location((rp - rf + shift, 0, 0)) * Location((0, 0, 0), (0, 0, -angle * ratio))
    return turn * Location((rp + rf + shift, 0, 0)) * Location((0, 0, 0), (0, 0, 180 + half_tooth + angle * ratio))


def mesh_problems(fa: str, va: Values, fb: str, vb: Values) -> list[str]:
    """Why two gears cannot mesh: module, helix hand, ring smaller than the pinion, bevel pairing."""
    out = []
    (fa, va), (fb, vb) = as_gear(fa, va), as_gear(fb, vb)
    if fa not in GEAR_FAMILIES or fb not in GEAR_FAMILIES:
        return [f"mesh needs two gears, got {fa} and {fb}"]
    if abs(float(va["module_mm"]) - float(vb["module_mm"])) > 1e-6:
        out.append(f"modules differ: m{va['module_mm']} and m{vb['module_mm']}")
    if fa == fb == "spur_gear":
        ba, bb = _helix(va), _helix(vb)
        if abs(ba - bb) > 1e-6:
            out.append(f"helix angles differ: {ba} and {bb} deg")
        elif ba and (va.get("hand") or "right") == (vb.get("hand") or "right"):
            out.append("external helical gears need opposite hands")
    if "internal_gear" in (fa, fb):
        ring, pin = (va, vb) if fa == "internal_gear" else (vb, va)
        if int(ring["teeth"]) - int(pin.get("teeth") or 0) < 8:
            out.append("ring gear needs at least 8 more teeth than the pinion")
    if (fa == "bevel_gear") != (fb == "bevel_gear"):
        out.append("a bevel gear meshes only with a bevel gear")
    if fa == fb == "bevel_gear" and (int(va["mate_teeth"]) != int(vb["teeth"]) or int(vb["mate_teeth"]) != int(va["teeth"])):
        out.append("bevel pair: each gear's mate_teeth must be the other's teeth")
    if ("worm" in (fa, fb)) != ("worm_wheel" in (fa, fb)):
        out.append("a worm meshes only with a worm wheel")
    return out
