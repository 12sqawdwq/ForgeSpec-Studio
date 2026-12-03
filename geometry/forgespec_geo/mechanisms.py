"""Mechanism part families for larger assemblies: turbomachinery, piston engines, mobile robots.

Each family has param specs, interface frames (origin, z axis, x axis in part-local
coordinates), a build123d generator and an expected bounding box. Frames follow two
conventions that make mates compose: side faces use x = local up (+Z), top and bottom faces use
x = +X, and an axis frame's z runs along the part's axis.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

Values = dict[str, Any]
Vec = tuple[float, float, float]


@dataclass
class Frame:
    origin: Vec
    z: Vec
    x: Vec


UP: Vec = (0, 0, 1)
DOWN: Vec = (0, 0, -1)
PX: Vec = (1, 0, 0)


def val(v: Values, name: str, fallback: float) -> float:
    x = v.get(name)
    return float(x) if x not in (None, "", 0) else float(fallback)


def box_faces(lx: float, ly: float, z0: float, z1: float, cx: float = 0.0) -> dict[str, tuple[str, list[Frame]]]:
    """Face frames of an axis-aligned box centred on x = cx, y = 0, spanning z0..z1."""
    zm = (z0 + z1) / 2
    return {
        "top": ("plane", [Frame((cx, 0, z1), UP, PX)]),
        "bottom": ("plane", [Frame((cx, 0, z0), DOWN, PX)]),
        "front": ("face", [Frame((cx + lx / 2, 0, zm), (1, 0, 0), UP)]),
        "back": ("face", [Frame((cx - lx / 2, 0, zm), (-1, 0, 0), UP)]),
        "left": ("face", [Frame((cx, ly / 2, zm), (0, 1, 0), UP)]),
        "right": ("face", [Frame((cx, -ly / 2, zm), (0, -1, 0), UP)]),
    }


# ---- turbomachinery -----------------------------------------------------------------------

def casing_frames(v: Values):
    length = float(v["length_mm"])
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "inlet": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
        "outlet": ("plane", [Frame((0, 0, length), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),  # inlet/outlet under the names stacks use
        "top": ("plane", [Frame((0, 0, length), UP, PX)]),
    }


def _casing_stations(v: Values) -> list[tuple[float, float]]:
    length = float(v["length_mm"])
    r_in = float(v["inlet_diameter_mm"]) / 2
    r_out = float(v["outlet_diameter_mm"]) / 2
    r_max = val(v, "max_diameter_mm", 2 * max(r_in, r_out)) / 2
    return [(r_in, 0.0), (r_max, 0.3 * length), (r_max, 0.6 * length), (r_out, length)]


def casing_gen(v: Values):
    from build123d import Axis, Polyline, make_face, revolve

    wall = val(v, "wall_mm", 3)
    outer = _casing_stations(v)
    pts = [(r, 0, z) for r, z in outer] + [(r - wall, 0, z) for r, z in reversed(outer)]
    return revolve(make_face(Polyline(*pts, close=True)), Axis.Z, 360)


def casing_bbox(v: Values):
    d = 2 * max(r for r, _ in _casing_stations(v))
    return d, d, float(v["length_mm"])


def blade_disk_frames(v: Values):
    w = float(v["axial_width_mm"])
    return {
        "axis": ("axis", [Frame((0, 0, w / 2), UP, PX)]),
        "bore": ("hole", [Frame((0, 0, w / 2), UP, PX)]),  # the bore is derived from a mated shaft when not given
        "front": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
        "rear": ("plane", [Frame((0, 0, w), UP, PX)]),
        "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),  # front/rear under the names stacks use
        "top": ("plane", [Frame((0, 0, w), UP, PX)]),
    }


def blade_disk_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    hub_r = float(v["hub_diameter_mm"]) / 2
    tip_r = float(v["tip_diameter_mm"]) / 2
    w = float(v["axial_width_mm"])
    n = int(v["blade_count"])
    t = val(v, "blade_thickness_mm", max(1.0, 0.04 * w))
    stagger = val(v, "stagger_deg", 35)
    chord = w / max(math.cos(math.radians(stagger)), 0.35)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(hub_r, w, align=mn)
    span = tip_r - hub_r + 1.0
    blade = Box(span, t, chord)
    for i in range(n):
        body += Location((0, 0, w / 2), (0, 0, 360 * i / n)) * Location((hub_r - 1.0 + span / 2, 0, 0), (stagger, 0, 0)) * blade
    body = body & Cylinder(tip_r, w, align=mn)
    bore = val(v, "bore_diameter_mm", 0)
    if bore:
        body -= Cylinder(bore / 2, w, align=mn)
    return body


def blade_disk_bbox(v: Values):
    return None, None, float(v["axial_width_mm"])


# ---- piston engine ------------------------------------------------------------------------

CRANK_PHASES = {1: [0], 2: [0, 180], 3: [0, 240, 120], 4: [0, 180, 180, 0], 6: [0, 240, 120, 120, 240, 0]}


def _cyl_positions(n: int, spacing: float) -> list[float]:
    return [(i - (n - 1) / 2) * spacing for i in range(n)]


def piston_frames(v: Values):
    h = float(v["height_mm"])
    pin_z = val(v, "pin_height_mm", 0.4 * h)
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "top": ("plane", [Frame((0, 0, h), UP, PX)]),
        # pin axis along local Y; x = piston axis so a rod's x (towards the piston) maps to up
        "pin": ("axis", [Frame((0, 0, pin_z), (0, 1, 0), UP)]),
    }


def piston_gen(v: Values):
    from build123d import Align, Cylinder, Location

    d = float(v["diameter_mm"])
    h = float(v["height_mm"])
    pin_z = val(v, "pin_height_mm", 0.4 * h)
    pin_d = float(v["pin_diameter_mm"])
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(d / 2, h, align=mn)
    crown = val(v, "crown_thickness_mm", 0.15 * h)
    body -= Cylinder(0.4 * d, h - crown, align=mn)
    body -= Location((0, 0, pin_z), (90, 0, 0)) * Cylinder(pin_d / 2, d + 2)
    gw, gd = max(0.6, 0.025 * h), 0.03 * d
    for k in range(3):
        z = h - 0.1 * h - k * 0.07 * h
        body -= Location((0, 0, z)) * (Cylinder(d / 2 + 1, gw) - Cylinder(d / 2 - gd, gw))
    dish = min(0.4 * crown, 2.0)
    body -= Location((0, 0, h - dish)) * Cylinder(0.32 * d, dish, align=mn)
    return body


def _piston_height_options(v: Values) -> list[tuple[str, str, bool]]:
    """About 0.7 x the diameter, and tall enough to enclose the pin (2.5 x pin diameter)."""
    try:
        d = float(v["diameter_mm"])
    except (KeyError, TypeError, ValueError):
        return []
    try:
        pin = float(v["pin_diameter_mm"])
    except (KeyError, TypeError, ValueError):
        pin = 0.0
    rec = 5 * math.ceil(max(0.7 * d, 2.5 * pin) / 5)
    return [(f"{rec:g} mm（推荐，约 0.7 倍直径）", f"{rec:g}", True), (f"{rec + 10:g} mm", f"{rec + 10:g}", False)]


def piston_bbox(v: Values):
    d = float(v["diameter_mm"])
    return d, d, float(v["height_mm"])


def _rod(v: Values):
    c = float(v["center_distance_mm"])
    big = float(v["big_end_diameter_mm"])
    small = float(v["small_end_diameter_mm"])
    t = float(v["thickness_mm"])
    return c, big, small, t, 1.7 * big, 1.7 * small


def connecting_rod_frames(v: Values):
    c, *_ = _rod(v)
    return {"big_end": ("axis", [Frame((0, 0, 0), UP, PX)]), "small_end": ("axis", [Frame((c, 0, 0), UP, PX)])}


def connecting_rod_gen(v: Values):
    from build123d import Box, Cylinder, Location

    c, big, small, t, bo, so = _rod(v)
    body = Cylinder(bo / 2, t) + Location((c, 0, 0)) * Cylinder(so / 2, t)
    body += Location((c / 2, 0, 0)) * Box(c - bo / 2, 0.45 * so + 0.2 * bo, t)
    body -= Cylinder(big / 2, t) + Location((c, 0, 0)) * Cylinder(small / 2, t)
    shank = c - bo / 2 - so / 2
    if shank > 4:
        pw, pd = 0.55 * (0.45 * so + 0.2 * bo), 0.3 * t
        x0 = bo / 2 + 0.1 * shank
        for side in (-1, 1):
            body -= Location((x0 + 0.4 * shank, 0, side * (t / 2 - pd / 2))) * Box(0.8 * shank, pw, pd)
    return body


def connecting_rod_bbox(v: Values):
    c, _, _, t, bo, so = _rod(v)
    return c + bo / 2 + so / 2, bo, t


def camshaft_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])}


def camshaft_gen(v: Values):
    from build123d import Cylinder, Location

    d = float(v["diameter_mm"])
    length = float(v["length_mm"])
    n = int(v["lobe_count"])
    lift = val(v, "lobe_lift_mm", 0.3 * d)
    width = val(v, "lobe_width_mm", 0.8 * d)
    spacing = val(v, "lobe_spacing_mm", length / (n + 1))
    if n > 1:
        spacing = min(spacing, (length - width) / (n - 1))  # keep every lobe on the shaft
    from build123d import Circle, extrude, make_hull

    body = Cylinder(d / 2, length)
    base = 0.6 * d
    nose = max(0.35 * d, base - lift / 2)
    lobe_face = make_hull(Circle(base).edges() + (Location((base + lift - nose, 0)) * Circle(nose)).edges())
    lobe = Location((0, 0, -width / 2)) * extrude(lobe_face, width)
    zs = _cyl_positions(n, spacing)
    for i, z in enumerate(zs):
        body += Location((0, 0, z), (0, 0, 360 * i * 0.381966)) * lobe  # spread lobe phases
    # Journals between lobe pairs.
    for a, b in zip(zs[1::2], zs[2::2]):
        body += Location((0, 0, (a + b) / 2)) * Cylinder(0.55 * d, min(0.5 * d, b - a - width - 1))
    return body


def camshaft_bbox(v: Values):
    return None, None, float(v["length_mm"])


# ---- mobile robots ------------------------------------------------------------------------

def wheel_frames(v: Values):
    w = float(v["width_mm"])
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "hub_face": ("plane", [Frame((0, 0, -w / 2), DOWN, PX)]),  # inner side face, outward normal; mounts face to face
    }


def wheel_gen(v: Values):
    from build123d import Cylinder

    d = float(v["diameter_mm"])
    w = float(v["width_mm"])
    hub = val(v, "hub_diameter_mm", 0.3 * d)
    tire = val(v, "tire_thickness_mm", 0.12 * d)
    body = Cylinder(d / 2, w) - Cylinder(d / 2 - tire, w)
    body += Cylinder(d / 2 - tire + 0.5, 0.3 * w)
    body += Cylinder(hub / 2, w)
    bore = val(v, "bore_diameter_mm", 0)
    if bore:
        body -= Cylinder(bore / 2, w)
    return body


def wheel_bbox(v: Values):
    d = float(v["diameter_mm"])
    return d, d, float(v["width_mm"])


def _motor(v: Values):
    d = float(v["diameter_mm"])
    length = float(v["length_mm"])
    return d, length, val(v, "shaft_diameter_mm", 0.2 * d), val(v, "shaft_length_mm", 0.4 * length)


def motor_frames(v: Values):
    d, length, sd, sl = _motor(v)
    return {
        "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
        "face": ("plane", [Frame((0, 0, length), UP, PX)]),
        "axis": ("axis", [Frame((0, 0, length / 2), UP, PX)]),
        "shaft_end": ("axis", [Frame((0, 0, length + sl), UP, PX)]),
    }


def motor_gen(v: Values):
    from build123d import Align, Cylinder, Location

    d, length, sd, sl = _motor(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    return Cylinder(d / 2, length, align=mn) + Location((0, 0, length)) * Cylinder(sd / 2, sl, align=mn)


def motor_bbox(v: Values):
    d, length, _, sl = _motor(v)
    return d, d, length + sl


def _gimbal(v: Values):
    base = float(v["base_diameter_mm"])
    width = float(v["width_mm"])
    h = float(v["height_mm"])
    t = float(v["thickness_mm"])
    return base, width, h, t, val(v, "pitch_height_mm", 0.75 * h)


def gimbal_frames(v: Values):
    base, width, h, t, pz = _gimbal(v)
    return {
        "base": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
        "yaw_axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "pitch_axis": ("axis", [Frame((0, -(width / 2 + t), pz), (0, -1, 0), UP)]),
        "barrel": ("axis", [Frame((0, 0, pz), (1, 0, 0), UP)]),
    }


def gimbal_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    base, width, h, t, _ = _gimbal(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(base / 2, t, align=mn)
    depth = 0.4 * base
    for side in (-1, 1):
        body += Location((0, side * (width / 2 + t / 2), 0)) * Box(depth, t, h, align=mn)
    return body


def gimbal_bbox(v: Values):
    base, width, h, t, _ = _gimbal(v)
    return max(base, 0.4 * base), max(base, width + 2 * t), h


def _leg(v: Values):
    s = float(v["hip_spacing_mm"])
    a = float(v["thigh_length_mm"])
    b = float(v["shin_length_mm"])
    w = float(v["link_width_mm"])
    t = float(v["link_thickness_mm"])
    h = val(v, "stance_height_mm", 0.75 * (a + b))
    return s, a, b, w, t, h


def five_bar_points(v: Values) -> tuple[list[tuple[float, float]], list[tuple[float, float]], tuple[float, float]]:
    """Hips, knees and foot of a symmetric five-bar leg in the leg plane (x forward, z up)."""
    s, a, b, _, _, h = _leg(v)
    foot = (0.0, -h)
    hips = [(-s / 2, 0.0), (s / 2, 0.0)]
    knees = []
    for hx, hz in hips:
        dx, dz = foot[0] - hx, foot[1] - hz
        d = math.hypot(dx, dz)
        if d > a + b or d < abs(a - b):
            raise ValueError("five-bar leg cannot reach the stance height")
        along = (a * a - b * b + d * d) / (2 * d)
        off = math.sqrt(max(a * a - along * along, 0.0))
        mx, mz = hx + along * dx / d, hz + along * dz / d
        side = 1 if hx > 0 else -1  # knees bend outward
        cands = [(mx + off * dz / d, mz - off * dx / d), (mx - off * dz / d, mz + off * dx / d)]
        knees.append(max(cands, key=lambda p: side * p[0]))
    return hips, knees, foot


def five_bar_leg_frames(v: Values):
    _, _, _, _, t, h = _leg(v)
    return {
        "hip": ("plane", [Frame((0, -t, 0), (0, -1, 0), UP)]),  # inner face at the hips, outward normal; mounts face to face
        "mount": ("plane", [Frame((0, -t, 0), (0, -1, 0), UP)]),
        "foot": ("axis", [Frame((0, t, -h), (0, 1, 0), UP)]),  # outer face, mount a wheel's hub_face here
    }


def five_bar_leg_gen(v: Values):
    from build123d import Box, Cylinder, Location

    _, _, _, w, t, _ = _leg(v)
    hips, knees, foot = five_bar_points(v)

    def link(p, q, y):
        length = math.hypot(q[0] - p[0], q[1] - p[1])
        ang = math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))
        bar = Location(((p[0] + q[0]) / 2, y, (p[1] + q[1]) / 2), (0, -ang, 0)) * Box(length, t, w)
        for x, z in (p, q):
            bar += Location((x, y, z), (90, 0, 0)) * Cylinder(w / 2, t)
        return bar

    body = None
    for hip, knee in zip(hips, knees):
        for part in (link(hip, knee, -t / 2), link(knee, foot, t / 2)):
            body = part if body is None else body + part
    return body


def five_bar_leg_bbox(v: Values):
    _, _, _, _, t, _ = _leg(v)
    return None, 2 * t, None


@dataclass
class Mechanism:
    title: str
    params: list  # list[ParamSpec], filled in families.py to avoid a circular import
    frames: Callable[[Values], dict]
    gen: Callable[[Values], Any]
    bbox: Callable[[Values], tuple]
    describe: str
    holes: Callable[[Values], dict] | None = None  # name -> engine.HoleSet: bolt holes with thread size and type
    hole_names: tuple[str, ...] = ()
    # values -> [(param, message, options)]: conflicts with the standard tables, raised as required gaps
    conflicts: Callable[[Values], list] | None = None
    # values -> [(name, label, value, unit, rule)]: dimensions looked up from a standard table, reported with source "standard"
    looked_up: Callable[[Values], list] | None = None


def specs(ParamSpec) -> dict[str, Mechanism]:
    from . import brakes, conveyor, gear_pump, hoisting, hub_exterior, lift, mounts, planar, process_parts, reducers, sections, unit_supports, workshop
    from . import arrangements, ball_screws, belts, hydraulics, pneumatics, piping, lead_screws, linear_guides, manifolds, tanks, plain, slewing, chains, couplings, engine, fasteners, fits, gears, housings, lubrication, rivets, seals, springs, timing

    P = ParamSpec
    return {**engine.specs(P, Mechanism), **gears.specs(P, Mechanism), **couplings.specs(P, Mechanism), **seals.specs(P, Mechanism), **belts.specs(P, Mechanism), **chains.specs(P, Mechanism), **timing.specs(P, Mechanism), **housings.specs(P, Mechanism), **arrangements.specs(P, Mechanism), **plain.specs(P, Mechanism), **slewing.specs(P, Mechanism), **fasteners.specs(P, Mechanism), **rivets.specs(P, Mechanism), **fits.specs(P, Mechanism), **lubrication.specs(P, Mechanism), **springs.specs(P, Mechanism), **lead_screws.specs(P, Mechanism), **ball_screws.specs(P, Mechanism), **linear_guides.specs(P, Mechanism), **hydraulics.specs(P, Mechanism), **pneumatics.specs(P, Mechanism), **piping.specs(P, Mechanism), **manifolds.specs(P, Mechanism), **tanks.specs(P, Mechanism), **{
        **sections.specs(P, Mechanism),
        **hub_exterior.specs(P, Mechanism),
        **mounts.specs(P, Mechanism),
        **workshop.specs(P, Mechanism),
        **process_parts.specs(P, Mechanism),
        **planar.specs(P, Mechanism),
        **hoisting.specs(P, Mechanism),
        **brakes.specs(P, Mechanism),
        **lift.specs(P, Mechanism),
        **conveyor.specs(P, Mechanism),
        **gear_pump.specs(P, Mechanism),
        **unit_supports.specs(P, Mechanism),
        **reducers.specs(P, Mechanism),
        "casing": Mechanism("Revolved casing / nacelle", [
            P("length_mm", "长度", required=True), P("inlet_diameter_mm", "进口直径", required=True),
            P("outlet_diameter_mm", "出口直径", required=True), P("max_diameter_mm", "最大直径"), P("wall_mm", "壁厚", default=3)],
            casing_frames, casing_gen, casing_bbox, "axis/inlet at z=0, outlet at z=length; place rotors coaxial to axis with offset"),
        "blade_disk": Mechanism("Bladed disk (fan, compressor or turbine stage)", [
            P("hub_diameter_mm", "轮毂直径", required=True), P("tip_diameter_mm", "叶尖直径", required=True),
            P("blade_count", "叶片数", None, "int", required=True), P("axial_width_mm", "轴向宽度", required=True),
            P("blade_thickness_mm", "叶片厚度"), P("stagger_deg", "安装角", "deg", default=35), P("bore_diameter_mm", "中心孔直径")],
            blade_disk_frames, blade_disk_gen, blade_disk_bbox, "axis at mid-width; bore for the shaft"),
        "piston": Mechanism("Piston", [
            P("diameter_mm", "直径", required=True), P("height_mm", "高度", required=True, options=_piston_height_options),
            P("pin_diameter_mm", "活塞销直径", required=True),
            P("pin_height_mm", "销孔高度")],
            piston_frames, piston_gen, piston_bbox, "pin (mate revolute to a rod's small_end), axis, top"),
        "connecting_rod": Mechanism("Connecting rod", [
            P("center_distance_mm", "中心距", required=True), P("big_end_diameter_mm", "大头孔径", required=True),
            P("small_end_diameter_mm", "小头孔径", required=True), P("thickness_mm", "厚度", required=True)],
            connecting_rod_frames, connecting_rod_gen, connecting_rod_bbox, "big_end (mate revolute to crank_pins), small_end"),
        "camshaft": Mechanism("Camshaft", [
            P("diameter_mm", "轴径", required=True), P("length_mm", "长度", required=True), P("lobe_count", "凸轮数", None, "int", required=True),
            P("lobe_lift_mm", "升程"), P("lobe_width_mm", "凸轮宽度"), P("lobe_spacing_mm", "凸轮间距")],
            camshaft_frames, camshaft_gen, camshaft_bbox, "axis (centre)"),
        "wheel": Mechanism("Wheel with tire", [
            P("diameter_mm", "外径", required=True), P("width_mm", "宽度", required=True), P("hub_diameter_mm", "轮毂直径"),
            P("tire_thickness_mm", "轮胎厚度"), P("bore_diameter_mm", "轴孔直径")],
            wheel_frames, wheel_gen, wheel_bbox, "hub_face (inner side face: mate it to a motor shaft_end or a leg foot), axis (centre)"),
        "motor": Mechanism("Cylindrical motor", [
            P("diameter_mm", "外径", required=True), P("length_mm", "机身长度", required=True),
            P("shaft_diameter_mm", "轴径"), P("shaft_length_mm", "轴伸长度")],
            motor_frames, motor_gen, motor_bbox, "mount (back face, coincident to a chassis face), face, axis, shaft_end"),
        "gimbal": Mechanism("Two-axis gimbal yoke", [
            P("base_diameter_mm", "底座直径", required=True), P("width_mm", "叉内宽", required=True),
            P("height_mm", "高度", required=True), P("thickness_mm", "板厚", required=True), P("pitch_height_mm", "俯仰轴高度")],
            gimbal_frames, gimbal_gen, gimbal_bbox, "base / yaw_axis (bottom), pitch_axis (outside one fork arm), barrel (forward between the arms)"),
        "five_bar_leg": Mechanism("Symmetric five-bar leg", [
            P("hip_spacing_mm", "髋关节间距", required=True), P("thigh_length_mm", "大腿长", required=True),
            P("shin_length_mm", "小腿长", required=True), P("link_width_mm", "连杆宽", required=True),
            P("link_thickness_mm", "连杆厚", required=True), P("stance_height_mm", "站立高度")],
            five_bar_leg_frames, five_bar_leg_gen, five_bar_leg_bbox, "hip / mount (inner face at the hips: mate to a body left/right face), foot (outer face: mate a wheel hub_face or a motor mount)"),
    }}
