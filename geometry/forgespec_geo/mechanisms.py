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


def _block_dims(v: Values) -> tuple[int, float, float, float, float]:
    n = int(v["cylinders"])
    bore = float(v["bore_diameter_mm"])
    spacing = float(v["bore_spacing_mm"])
    end = val(v, "end_wall_mm", 0.4 * bore)
    return n, bore, spacing, n * spacing + 2 * end - (spacing - bore), end


def engine_block_frames(v: Values):
    n, bore, spacing, length, _ = _block_dims(v)
    deck = float(v["deck_height_mm"])
    width = float(v["width_mm"])
    out = box_faces(length, width, 0, deck)
    out["bores"] = ("hole", [Frame((x, 0, deck), UP, PX) for x in _cyl_positions(n, spacing)])
    out["crank_axis"] = ("axis", [Frame((0, 0, 0), (1, 0, 0), UP)])
    out["cam_axis"] = ("axis", [Frame((0, 0, deck + val(v, "cam_height_mm", 0.5 * bore)), (1, 0, 0), UP)])
    return out


def engine_block_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    n, bore, spacing, length, _ = _block_dims(v)
    deck = float(v["deck_height_mm"])
    width = float(v["width_mm"])
    body = Box(length, width, deck, align=(Align.CENTER, Align.CENTER, Align.MIN))
    for x in _cyl_positions(n, spacing):
        body -= Location((x, 0, 0)) * Cylinder(bore / 2, deck, align=(Align.CENTER, Align.CENTER, Align.MIN))
    trench = val(v, "crankcase_radius_mm", 0.95 * bore)
    body -= Location((0, 0, 0), (0, 90, 0)) * Cylinder(trench, length + 2)
    xs = _cyl_positions(n, spacing)
    # Recessed side panels leave a rib at every main bulkhead.
    depth = min(4.0, 0.04 * width)
    for x in xs:
        for side in (-1, 1):
            body -= Location((x, side * width / 2, 0.6 * deck)) * Box(0.72 * spacing, 2 * depth, 0.5 * deck)
    # Head bolt holes: four per cylinder, shared between neighbours.
    hy = bore / 2 + 0.12 * bore
    for x in sorted({round(x0 + d, 6) for x0 in xs for d in (-spacing / 2, spacing / 2)}):
        for y in (-hy, hy):
            body -= Location((x, y, deck)) * Cylinder(0.07 * bore, 0.5 * deck)
    # Cam bearing towers between cylinders, with a saddle for the camshaft.
    cam_z = deck + val(v, "cam_height_mm", 0.5 * bore)
    for i in range(n + 1):
        x = (i - n / 2) * spacing
        body += Location((x, 0, deck)) * Box(0.2 * bore, bore, cam_z - deck, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= Location((0, 0, cam_z), (0, 90, 0)) * Cylinder(0.35 * bore, length + 2)
    return body


def engine_block_bbox(v: Values):
    _, bore, _, length, _ = _block_dims(v)
    return length, float(v["width_mm"]), float(v["deck_height_mm"]) + val(v, "cam_height_mm", 0.5 * bore)


def _crank(v: Values):
    n = int(v["cylinders"])
    spacing = float(v["cylinder_spacing_mm"])
    throw = float(v["stroke_mm"]) / 2
    phases = CRANK_PHASES.get(n, [360 * i / n for i in range(n)])
    return n, spacing, throw, phases


def crankshaft_frames(v: Values):
    n, spacing, throw, phases = _crank(v)
    pins = []
    for z, phi in zip(_cyl_positions(n, spacing), phases):
        a = math.radians(phi)
        # Pin frames keep x = crank +X (radial "up" at phase 0) so mated rods all point the same way.
        pins.append(Frame((throw * math.cos(a), throw * math.sin(a), z), UP, PX))
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "crank_pins": ("axis", pins)}


def crankshaft_gen(v: Values):
    from build123d import Box, Cylinder, Location

    n, spacing, throw, phases = _crank(v)
    main_r = float(v["main_diameter_mm"]) / 2
    pin_r = float(v["pin_diameter_mm"]) / 2
    t = val(v, "web_thickness_mm", 0.15 * spacing)
    pin_len = 0.4 * spacing
    zs = _cyl_positions(n, spacing)
    half = pin_len / 2 + t  # each throw (webs + pin) occupies z_i +- half; main journals fill the rest
    cuts = [-n * spacing / 2] + [c for z in zs for c in (z - half, z + half)] + [n * spacing / 2]
    body = None
    for z0, z1 in zip(cuts[::2], cuts[1::2]):
        if z1 - z0 > 1e-6:
            seg = Location((0, 0, (z0 + z1) / 2)) * Cylinder(main_r, z1 - z0)
            body = seg if body is None else body + seg
    web_w = 2.6 * max(main_r, pin_r)
    web_len = throw + pin_r + main_r
    for z, phi in zip(_cyl_positions(n, spacing), phases):
        a = math.radians(phi)
        body += Location((throw * math.cos(a), throw * math.sin(a), z)) * Cylinder(pin_r, pin_len + 2 * t)
        for side in (-1, 1):
            zc = z + side * (pin_len / 2 + t / 2)
            web = Location(((throw + pin_r - main_r) / 2, 0, 0)) * Box(web_len, web_w, t)
            web = Location((0, 0, zc), (0, 0, phi)) * (web & Cylinder(throw + pin_r, t))  # arc rim: corners stay inside the swept circle
            body += web
            # Counterweight: a half disc on the side opposite the pin.
            cw_r = throw + 0.5 * main_r
            half = Cylinder(cw_r, t) & (Location((-cw_r / 2, 0, 0)) * Box(cw_r, 2 * cw_r, t))
            body += Location((0, 0, zc), (0, 0, phi)) * half
    return body


def crankshaft_bbox(v: Values):
    return None, None, int(v["cylinders"]) * float(v["cylinder_spacing_mm"])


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


def specs(ParamSpec) -> dict[str, Mechanism]:
    P = ParamSpec
    return {
        "casing": Mechanism("Revolved casing / nacelle", [
            P("length_mm", "长度", required=True), P("inlet_diameter_mm", "进口直径", required=True),
            P("outlet_diameter_mm", "出口直径", required=True), P("max_diameter_mm", "最大直径"), P("wall_mm", "壁厚", default=3)],
            casing_frames, casing_gen, casing_bbox, "axis/inlet at z=0, outlet at z=length; place rotors coaxial to axis with offset"),
        "blade_disk": Mechanism("Bladed disk (fan, compressor or turbine stage)", [
            P("hub_diameter_mm", "轮毂直径", required=True), P("tip_diameter_mm", "叶尖直径", required=True),
            P("blade_count", "叶片数", None, "int", required=True), P("axial_width_mm", "轴向宽度", required=True),
            P("blade_thickness_mm", "叶片厚度"), P("stagger_deg", "安装角", "deg", default=35), P("bore_diameter_mm", "中心孔直径")],
            blade_disk_frames, blade_disk_gen, blade_disk_bbox, "axis at mid-width; bore for the shaft"),
        "engine_block": Mechanism("Inline engine block", [
            P("cylinders", "缸数", None, "int", required=True), P("bore_diameter_mm", "缸径", required=True),
            P("bore_spacing_mm", "缸心距", required=True), P("deck_height_mm", "缸体高度", required=True), P("width_mm", "宽度", required=True),
            P("crankcase_radius_mm", "曲轴箱半径"), P("cam_height_mm", "凸轮轴高于缸顶")],
            engine_block_frames, engine_block_gen, engine_block_bbox, "crank_axis (along +X at z=0), cam_axis, bores (one frame per cylinder), faces"),
        "crankshaft": Mechanism("Crankshaft", [
            P("cylinders", "缸数", None, "int", required=True), P("cylinder_spacing_mm", "缸心距", required=True),
            P("stroke_mm", "行程", required=True), P("main_diameter_mm", "主轴颈直径", required=True),
            P("pin_diameter_mm", "连杆轴颈直径", required=True), P("web_thickness_mm", "曲柄臂厚")],
            crankshaft_frames, crankshaft_gen, crankshaft_bbox, "axis (centre), crank_pins (one frame per cylinder, x = crank up)"),
        "piston": Mechanism("Piston", [
            P("diameter_mm", "直径", required=True), P("height_mm", "高度", required=True), P("pin_diameter_mm", "活塞销直径", required=True),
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
    }
