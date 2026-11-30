"""Inline piston-engine families that bolt together.

Every hole a bolt passes through or threads into is a HoleSet: entry points, direction into the
material, depth, thread size and type. Mating parts compute their holes from the same layout
function on the same (inherited) params, so the head bolt holes in the head and the tapped holes
in the block line up by construction instead of by model arithmetic.

Coordinates follow mechanisms.py: the block's crank axis runs along +X at z = 0 and its deck is
at z = deck height; parts that hang below the block (bearing caps, oil pan) have their mating
face at z = 0 and their body below it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .mechanisms import CRANK_PHASES, DOWN, PX, UP, Frame, Values, Vec, _cyl_positions, box_faces, val


@dataclass
class HoleSet:
    pts: list[tuple[Vec, Vec]]  # (entry point on the surface, unit direction into the material)
    depth: float  # material along the hole; the clamp length for clearance holes
    size: str  # thread designation, e.g. "M10"
    type: str  # clearance | counterbore | tapped

    @property
    def seat(self) -> float:
        """Distance from the entry to where a screw head seats (the counterbore floor)."""
        if self.type != "counterbore":
            return 0.0
        from . import standards as S

        cb = S.counterbore(self.size)
        return cb[1] if cb else 0.0


def bolt_for(d: float) -> str:
    """Thread size for a bolt sized to a nominal diameter, from the sizes the table carries."""
    for size, limit in (("M6", 7), ("M8", 9), ("M10", 11), ("M12", 14)):
        if d <= limit:
            return size
    return "M16"


def drill(body, holes: HoleSet):
    from build123d import Align, Cylinder, Location, Plane

    from . import standards as S

    t = S.thread(holes.size) or {"d": 6.0, "pitch": 1.0}
    if holes.type == "tapped":
        r = (t["d"] - t["pitch"]) / 2
    else:
        r = (S.clearance_hole(holes.size) or t["d"] + 0.6) / 2
    cb = S.counterbore(holes.size) if holes.type == "counterbore" else None
    for pos, d in holes.pts:
        plane = Plane(origin=pos, z_dir=d)
        body -= Location(plane) * Cylinder(r, holes.depth, align=(Align.CENTER, Align.CENTER, Align.MIN))
        if cb:
            body -= Location(plane) * Cylinder(cb[0] / 2, cb[1], align=(Align.CENTER, Align.CENTER, Align.MIN))
    return body


def hole_frames_of(holes: dict[str, HoleSet]) -> dict[str, tuple[str, list[Frame]]]:
    return {n: ("thread" if h.type == "tapped" else "hole", [Frame(p, tuple(-c for c in d), PX if abs(d[2]) > 0.5 else UP) for p, d in h.pts])
            for n, h in holes.items()}


# ---- shared layout --------------------------------------------------------------------------

@dataclass
class Layout:
    n: int
    bore: float
    spacing: float
    length: float
    width: float
    xs: list[float]  # cylinder centres
    bulkheads: list[float]  # main bearing positions
    bulkhead_w: float
    main_r: float  # main bearing saddle radius
    trench_r: float  # crankcase radius between bulkheads
    head_bolt: str
    head_bolt_xy: list[tuple[float, float]]
    cap_bolt: str
    cap_bolt_y: float
    cap_half_y: float
    cap_h: float
    pan_bolt: str
    pan_bolt_xy: list[tuple[float, float]]


def layout(v: Values) -> Layout:
    n = int(v["cylinders"])
    bore = float(v["bore_diameter_mm"])
    spacing = float(v["bore_spacing_mm"])
    end = val(v, "end_wall_mm", 0.4 * bore)
    length = n * spacing + 2 * end - (spacing - bore)
    width = float(v["width_mm"])
    xs = _cyl_positions(n, spacing)
    bulkheads = [(i - n / 2) * spacing for i in range(n + 1)]
    main_r = val(v, "main_bearing_diameter_mm", 0.7 * bore) / 2
    trench_r = val(v, "crankcase_radius_mm", 0.95 * bore)
    head_bolt = v.get("head_bolt_size") or bolt_for(0.125 * bore)
    hy = bore / 2 + 0.12 * bore
    cap_bolt = v.get("main_cap_bolt_size") or bolt_for(0.1 * bore)
    cd = _d(cap_bolt)
    cap_bolt_y = main_r + 0.9 * cd + 3
    pan_bolt = v.get("pan_bolt_size") or "M6"
    rail_y = max((trench_r + width / 2) / 2, trench_r + 6 + 0.85 * _d(pan_bolt))  # the pan tub stays outside the crankcase swing
    pan_x = xs + [-(length / 2 - 12), length / 2 - 12]
    return Layout(
        n, bore, spacing, length, width, xs, bulkheads, val(v, "bulkhead_width_mm", 0.25 * spacing), main_r, trench_r,
        head_bolt, [(x, y) for x in bulkheads for y in (-hy, hy)],
        cap_bolt, cap_bolt_y, cap_bolt_y + cd + 4, val(v, "cap_height_mm", 1.8 * main_r),
        pan_bolt, [(x, y) for x in pan_x for y in (-rail_y, rail_y)],
    )


def _d(size: str) -> float:
    from . import standards as S

    return float((S.thread(size) or {"d": 8.0})["d"])


BLOCK_SHARED = ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm", "end_wall_mm", "main_bearing_diameter_mm",
                "crankcase_radius_mm", "bulkhead_width_mm", "head_bolt_size", "main_cap_bolt_size", "pan_bolt_size", "cap_height_mm")


# ---- engine block -----------------------------------------------------------------------------

def engine_block_holes(v: Values) -> dict[str, HoleSet]:
    L = layout(v)
    deck = float(v["deck_height_mm"])
    out = {"head_bolt_holes": HoleSet([((x, y, deck), DOWN) for x, y in L.head_bolt_xy], 2.2 * _d(L.head_bolt), L.head_bolt, "tapped")}
    if v.get("main_caps", "yes") != "no":
        out["main_cap_holes"] = HoleSet([((x, y, 0), UP) for x in L.bulkheads for y in (-L.cap_bolt_y, L.cap_bolt_y)], 2.5 * _d(L.cap_bolt), L.cap_bolt, "tapped")
        out["pan_holes"] = HoleSet([((x, y, 0), UP) for x, y in L.pan_bolt_xy], 2.0 * _d(L.pan_bolt), L.pan_bolt, "tapped")
    return out


def engine_block_frames(v: Values):
    L = layout(v)
    deck = float(v["deck_height_mm"])
    out = box_faces(L.length, L.width, 0, deck)
    out["bores"] = ("hole", [Frame((x, 0, deck), UP, PX) for x in L.xs])
    out["crank_axis"] = ("axis", [Frame((0, 0, 0), (1, 0, 0), UP)])
    out["cam_axis"] = ("axis", [Frame((0, 0, deck + val(v, "cam_height_mm", 0.5 * L.bore)), (1, 0, 0), UP)])
    out["main_caps"] = ("plane", [Frame((x, 0, 0), DOWN, PX) for x in L.bulkheads])
    out.update(hole_frames_of(engine_block_holes(v)))
    return out


def engine_block_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    L = layout(v)
    deck = float(v["deck_height_mm"])
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Box(L.length, L.width, deck, align=mn)
    for x in L.xs:
        body -= Location((x, 0, 0)) * Cylinder(L.bore / 2, deck, align=mn)
    # Crankcase between the main bulkheads; each bulkhead keeps a saddle for its main journal.
    edges = [-L.length / 2 - 1] + [c for b in L.bulkheads for c in (b - L.bulkhead_w / 2, b + L.bulkhead_w / 2)] + [L.length / 2 + 1]
    for x0, x1 in zip(edges[::2], edges[1::2]):
        if x1 - x0 > 1e-6:
            body -= Location(((x0 + x1) / 2, 0, 0), (0, 90, 0)) * Cylinder(L.trench_r, x1 - x0)
    body -= Location((0, 0, 0), (0, 90, 0)) * Cylinder(L.main_r, L.length + 2)
    body -= Location((0, 0, -L.trench_r / 2)) * Box(L.length + 2, L.width + 2, L.trench_r)  # nothing below the crank axis
    depth = min(4.0, 0.04 * L.width)
    for x in L.xs:
        for side in (-1, 1):
            body -= Location((x, side * L.width / 2, 0.6 * deck)) * Box(0.72 * L.spacing, 2 * depth, 0.5 * deck)
    for holes in engine_block_holes(v).values():
        body = drill(body, holes)
    if v.get("cam_towers", "yes") != "no":
        cam_z = deck + val(v, "cam_height_mm", 0.5 * L.bore)
        for x in L.bulkheads:
            body += Location((x, 0, deck)) * Box(0.2 * L.bore, L.bore, cam_z - deck, align=mn)
        body -= Location((0, 0, cam_z), (0, 90, 0)) * Cylinder(0.35 * L.bore, L.length + 2)
    return body


def engine_block_bbox(v: Values):
    L = layout(v)
    towers = val(v, "cam_height_mm", 0.5 * L.bore) if v.get("cam_towers", "yes") != "no" else 0
    return L.length, L.width, float(v["deck_height_mm"]) + towers


# ---- crankshaft -----------------------------------------------------------------------------

def _crank(v: Values):
    n = int(v["cylinders"])
    spacing = float(v["cylinder_spacing_mm"])
    throw = float(v["stroke_mm"]) / 2
    phases = CRANK_PHASES.get(n, [360 * i / n for i in range(n)])
    main_r = float(v["main_diameter_mm"]) / 2
    nose = val(v, "nose_length_mm", 0.4 * spacing)
    flange_d = val(v, "flange_diameter_mm", 3.6 * main_r)
    flange_t = val(v, "flange_thickness_mm", 0.12 * spacing)
    # the flange's inner face stays clear of the block and pan end walls: a thicker flange grows outwards
    tail = val(v, "tail_length_mm", 0.48 * spacing + flange_t)
    return n, spacing, throw, phases, main_r, nose, tail, flange_d, flange_t


def crank_flange_inner_face(v: Values) -> float:
    """Axial position of the rear flange's inner face, from the crank centre."""
    n, spacing, *_, tail, _, flange_t = _crank(v)
    return n * spacing / 2 + tail - flange_t


def crank_flange_bolts(v: Values) -> tuple[str, int, float]:
    *_, main_r, _, _, flange_d, _ = _crank(v)
    return v.get("flywheel_bolt_size") or bolt_for(0.3 * main_r), int(v.get("flywheel_bolt_count") or 6), 0.62 * flange_d


def crankshaft_holes(v: Values) -> dict[str, HoleSet]:
    n, spacing, *_, tail, _, flange_t = _crank(v)
    size, count, bcd = crank_flange_bolts(v)
    z = n * spacing / 2 + tail
    pts = [((bcd / 2 * math.cos(2 * math.pi * i / count), bcd / 2 * math.sin(2 * math.pi * i / count), z), DOWN) for i in range(count)]
    return {"flywheel_holes": HoleSet(pts, flange_t, size, "tapped")}


def crankshaft_frames(v: Values):
    n, spacing, throw, phases, _, nose, tail, _, _ = _crank(v)
    pins = []
    for z, phi in zip(_cyl_positions(n, spacing), phases):
        a = math.radians(phi)
        # Pin frames keep x = crank +X (radial "up" at phase 0) so mated rods all point the same way.
        pins.append(Frame((throw * math.cos(a), throw * math.sin(a), z), UP, PX))
    out = {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "crank_pins": ("axis", pins),
        "flange": ("plane", [Frame((0, 0, n * spacing / 2 + tail), UP, PX)]),
        "nose": ("plane", [Frame((0, 0, -n * spacing / 2 - nose), DOWN, PX)]),
    }
    out.update(hole_frames_of(crankshaft_holes(v)))
    return out


def crankshaft_gen(v: Values):
    from build123d import Box, Cylinder, Location

    n, spacing, throw, phases, main_r, nose, tail, flange_d, flange_t = _crank(v)
    pin_r = float(v["pin_diameter_mm"]) / 2
    t = val(v, "web_thickness_mm", 0.15 * spacing)
    pin_len = 0.4 * spacing
    zs = _cyl_positions(n, spacing)
    half = pin_len / 2 + t  # each throw (webs + pin) occupies z_i +- half; main journals fill the rest
    z_front, z_rear = -n * spacing / 2 - nose, n * spacing / 2 + tail
    cuts = [z_front] + [c for z in zs for c in (z - half, z + half)] + [z_rear]
    body = None
    for z0, z1 in zip(cuts[::2], cuts[1::2]):
        if z1 - z0 > 1e-6:
            seg = Location((0, 0, (z0 + z1) / 2)) * Cylinder(main_r, z1 - z0)
            body = seg if body is None else body + seg
    body -= Location((0, 0, z_front + 0.3 * nose)) * (Cylinder(main_r + 1, 0.6 * nose) - Cylinder(0.75 * main_r, 0.6 * nose))  # pulley step
    body += Location((0, 0, z_rear - flange_t / 2)) * Cylinder(flange_d / 2, flange_t)
    web_w = 2.6 * max(main_r, pin_r)
    web_len = throw + pin_r + main_r
    for z, phi in zip(zs, phases):
        a = math.radians(phi)
        body += Location((throw * math.cos(a), throw * math.sin(a), z)) * Cylinder(pin_r, pin_len + 2 * t)
        for side in (-1, 1):
            zc = z + side * (pin_len / 2 + t / 2)
            web = Location(((throw + pin_r - main_r) / 2, 0, 0)) * Box(web_len, web_w, t)
            web = Location((0, 0, zc), (0, 0, phi)) * (web & Cylinder(throw + pin_r, t))  # arc rim: corners stay inside the swept circle
            body += web
            cw_r = throw + 0.5 * main_r
            half_disc = Cylinder(cw_r, t) & (Location((-cw_r / 2, 0, 0)) * Box(cw_r, 2 * cw_r, t))
            body += Location((0, 0, zc), (0, 0, phi)) * half_disc
    for holes in crankshaft_holes(v).values():
        body = drill(body, holes)
    return body


def crankshaft_bbox(v: Values):
    n, spacing, *_, nose, tail, _, _ = _crank(v)
    return None, None, n * spacing + nose + tail


# ---- cylinder head and valve cover ---------------------------------------------------------

def _head(v: Values):
    L = layout(v)
    h = val(v, "height_mm", 1.1 * L.bore)
    cam_d = val(v, "cam_diameter_mm", 0.3 * L.bore)
    cam_y = 0.22 * L.width
    cam_z = h + 1.05 * cam_d
    tower_half_y = 0.95 * cam_d + 5
    cover_half_y = cam_y + tower_half_y + 6
    cover_bolt = v.get("cover_bolt_size") or "M6"
    cover_bolt_y = cover_half_y + 7
    return L, h, cam_d, cam_y, cam_z, tower_half_y, cover_half_y, cover_bolt, cover_bolt_y


def cylinder_head_holes(v: Values) -> dict[str, HoleSet]:
    L, h, *_, cover_bolt, cover_bolt_y = _head(v)
    return {
        "head_bolt_holes": HoleSet([((x, y, h), DOWN) for x, y in L.head_bolt_xy], h, L.head_bolt, "counterbore"),
        "cover_holes": HoleSet([((x, y, h), DOWN) for x in L.xs for y in (-cover_bolt_y, cover_bolt_y)], 2.0 * _d(cover_bolt), cover_bolt, "tapped"),
    }


def cylinder_head_frames(v: Values):
    L, h, _, cam_y, cam_z, *_ = _head(v)
    out = box_faces(L.length, L.width, 0, h)
    out["cam_axes"] = ("axis", [Frame((0, y, cam_z), (1, 0, 0), UP) for y in (cam_y, -cam_y)])
    out["chambers"] = ("hole", [Frame((x, 0, 0), DOWN, PX) for x in L.xs])
    out.update(hole_frames_of(cylinder_head_holes(v)))
    return out


def cylinder_head_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    L, h, cam_d, cam_y, cam_z, tower_half_y, *_ = _head(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Box(L.length, L.width, h, align=mn)
    for x in L.xs:
        body -= Location((x, 0, 0)) * Cylinder(0.48 * L.bore, 0.1 * h, align=mn)  # combustion chamber
        body -= Location((x, 0, 0)) * Cylinder(0.07 * L.bore, h, align=mn)  # spark plug bore
        for side in (-1, 1):
            # intake / exhaust ports: two runners per side and cylinder
            for dx in (-0.2 * L.bore, 0.2 * L.bore):
                body -= Location((x + dx, side * L.width / 4, 0.45 * h), (90, 0, 0)) * Cylinder(0.13 * L.bore, L.width / 2 + 2)
        for dx in (-0.2 * L.bore, 0.2 * L.bore):  # valve guides from the chamber to the cam side
            for y in (-cam_y, cam_y):
                body -= Location((x + dx, 0.45 * y, 0)) * Cylinder(0.04 * L.bore, h, align=mn)
    for holes in cylinder_head_holes(v).values():
        body = drill(body, holes)
    tower_x = 0.2 * L.bore
    for x in L.xs:
        for y in (-cam_y, cam_y):
            tower = Location((x, y, h)) * Box(tower_x, 2 * tower_half_y, cam_z - h + tower_half_y - 2, align=mn)
            tower -= Location((x, y, cam_z), (0, 90, 0)) * Cylinder(0.95 * cam_d, tower_x + 2)
            body += tower
    return body


def cylinder_head_bbox(v: Values):
    L, h, _, _, cam_z, tower_half_y, *_ = _head(v)
    return L.length, L.width, cam_z + tower_half_y - 2


def _cover(v: Values):
    L, h, cam_d, cam_y, cam_z, tower_half_y, cover_half_y, cover_bolt, cover_bolt_y = _head(v)
    height = (cam_z - h) + tower_half_y + 6
    half_x = L.length / 2 - 10
    flange_t = val(v, "flange_thickness_mm", 6)
    wall = val(v, "wall_mm", 3)
    return L, height, half_x, cover_half_y, cover_bolt, cover_bolt_y, flange_t, wall


def valve_cover_holes(v: Values) -> dict[str, HoleSet]:
    L, _, _, _, cover_bolt, cover_bolt_y, flange_t, _ = _cover(v)
    return {"bolt_holes": HoleSet([((x, y, flange_t), DOWN) for x in L.xs for y in (-cover_bolt_y, cover_bolt_y)], flange_t, cover_bolt, "clearance")}


def valve_cover_frames(v: Values):
    L, height, half_x, *_ = _cover(v)
    out = {"bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "top": ("plane", [Frame((0, 0, height), UP, PX)])}
    out.update(hole_frames_of(valve_cover_holes(v)))
    return out


def valve_cover_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    L, height, half_x, half_y, cover_bolt, bolt_y, flange_t, wall = _cover(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Box(2 * half_x, 2 * half_y, height, align=mn)
    body -= Box(2 * (half_x - wall), 2 * (half_y - wall), height - wall, align=mn)
    flange = Box(2 * half_x + 20, 2 * (bolt_y + 7), flange_t, align=mn) - Box(2 * (half_x - wall), 2 * (half_y - wall), flange_t, align=mn)
    body += flange
    body += Location((L.xs[0] - 0.3 * L.spacing, 0, height)) * Cylinder(0.25 * L.bore, 8, align=mn)  # oil filler neck
    for k in range(5):  # stiffening ribs on the lid
        body += Location((0, (k - 2) * 0.35 * half_y, height)) * Box(1.6 * half_x, 3, 3, align=mn)
    for holes in valve_cover_holes(v).values():
        body = drill(body, holes)
    return body


def valve_cover_bbox(v: Values):
    _, height, half_x, _, _, bolt_y, _, _ = _cover(v)
    return 2 * half_x + 20, 2 * (bolt_y + 7), height + 8


# ---- below the block: main bearing caps, oil pan --------------------------------------------

def main_bearing_cap_holes(v: Values) -> dict[str, HoleSet]:
    L = layout(v)
    return {"bolt_holes": HoleSet([((0, y, -L.cap_h), UP) for y in (-L.cap_bolt_y, L.cap_bolt_y)], L.cap_h, L.cap_bolt, "clearance")}


def main_bearing_cap_frames(v: Values):
    L = layout(v)
    out = {"top": ("plane", [Frame((0, 0, 0), UP, PX)]), "bottom": ("plane", [Frame((0, 0, -L.cap_h), DOWN, PX)]),
           "axis": ("axis", [Frame((0, 0, 0), (1, 0, 0), UP)])}
    out.update(hole_frames_of(main_bearing_cap_holes(v)))
    return out


def main_bearing_cap_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    L = layout(v)
    body = Box(L.bulkhead_w, 2 * L.cap_half_y, L.cap_h, align=(Align.CENTER, Align.CENTER, Align.MAX))
    body -= Location((0, 0, 0), (0, 90, 0)) * Cylinder(L.main_r, L.bulkhead_w + 2)
    for side in (-1, 1):  # chamfer the lower corners
        body -= Location((0, side * L.cap_half_y, -L.cap_h), (45, 0, 0)) * Box(L.bulkhead_w + 2, 0.5 * L.cap_h, 0.5 * L.cap_h)
    for holes in main_bearing_cap_holes(v).values():
        body = drill(body, holes)
    return body


def main_bearing_cap_bbox(v: Values):
    L = layout(v)
    return L.bulkhead_w, 2 * L.cap_half_y, L.cap_h


def _pan(v: Values):
    L = layout(v)
    depth = val(v, "depth_mm", 1.4 * L.bore)
    flange_t = val(v, "flange_thickness_mm", 8)
    wall = val(v, "wall_mm", 4)
    head_r = 0.85 * _d(L.pan_bolt) + 1  # bolt head radius + 1 mm: the tub stays inside the bolt line
    tub_half_y = max(min(abs(y) for _, y in L.pan_bolt_xy) - head_r, L.trench_r + wall)
    # bolts run along the side rails only, so the tub covers the end bulkheads; its inside clears the end caps
    tub_half_x = max(L.length / 2 - 2, max(L.bulkheads) + L.bulkhead_w / 2 + 2 + wall)
    return L, depth, flange_t, wall, tub_half_x, tub_half_y


def oil_pan_holes(v: Values) -> dict[str, HoleSet]:
    L, _, flange_t, *_ = _pan(v)
    return {"bolt_holes": HoleSet([((x, y, -flange_t), UP) for x, y in L.pan_bolt_xy], flange_t, L.pan_bolt, "clearance")}


def oil_pan_frames(v: Values):
    L, depth, *_ = _pan(v)
    out = {"top": ("plane", [Frame((0, 0, 0), UP, PX)]), "bottom": ("plane", [Frame((0, 0, -depth), DOWN, PX)]),
           "drain": ("hole", [Frame((0.3 * L.length, 0, -depth), DOWN, PX)])}
    out.update(hole_frames_of(oil_pan_holes(v)))
    return out


def oil_pan_gen(v: Values):
    from build123d import Align, Box, Cylinder, Location

    L, depth, flange_t, wall, tub_x, tub_y = _pan(v)
    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    flange = Box(L.length, L.width, flange_t, align=mx) - Box(2 * (tub_x - wall), 2 * (tub_y - wall), flange_t, align=mx)
    tub = Box(2 * tub_x, 2 * tub_y, depth, align=mx) - Location((0, 0, 0)) * Box(2 * (tub_x - wall), 2 * (tub_y - wall), depth - wall, align=mx)
    body = flange + tub
    body -= Location((0, 0, 0), (0, 90, 0)) * Cylinder(L.main_r + 2, 2 * max(tub_x, L.length / 2) + 2)  # crank seal notches in the end walls
    body += Location((0.3 * L.length, 0, -depth)) * Cylinder(0.12 * L.bore, 6, align=mx)  # drain boss
    for k in range(1, 4):  # cooling fins on the sump floor
        body += Location((0, (k - 2) * 0.5 * tub_y, -depth)) * Box(1.6 * tub_x, 3, 6, align=mx)
    for holes in oil_pan_holes(v).values():
        body = drill(body, holes)
    return body


def oil_pan_bbox(v: Values):
    L, depth, _, _, tub_x, _ = _pan(v)
    return max(L.length, 2 * tub_x), L.width, depth + 6


# ---- rotating parts on the crank and the piston ---------------------------------------------

def _flywheel(v: Values):
    d = float(v["diameter_mm"])
    t = val(v, "thickness_mm", 0.12 * d)
    size = v.get("bolt_size") or "M8"
    count = int(v.get("bolt_count") or 6)
    bcd = val(v, "bolt_circle_diameter_mm", 0.3 * d)
    return d, t, size, count, bcd


def flywheel_holes(v: Values) -> dict[str, HoleSet]:
    d, t, size, count, bcd = _flywheel(v)
    pts = [((bcd / 2 * math.cos(2 * math.pi * i / count), bcd / 2 * math.sin(2 * math.pi * i / count), t), DOWN) for i in range(count)]
    return {"bolt_holes": HoleSet(pts, t, size, "clearance")}


def flywheel_frames(v: Values):
    d, t, *_ = _flywheel(v)
    out = {"mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "face": ("plane", [Frame((0, 0, t), UP, PX)]),
           "axis": ("axis", [Frame((0, 0, 0), UP, PX)])}
    out.update(hole_frames_of(flywheel_holes(v)))
    return out


def flywheel_gen(v: Values):
    from build123d import Align, Cylinder, Location, Polyline, extrude, make_face

    d, t, size, count, bcd = _flywheel(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    teeth = max(24, int(round(d / 3.2)))
    r_out, r_root = d / 2, d / 2 - 0.022 * d
    pts = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        da = math.pi / teeth
        for ang, r in ((a - 0.45 * da, r_root), (a - 0.2 * da, r_out), (a + 0.2 * da, r_out), (a + 0.45 * da, r_root)):
            pts.append((r * math.cos(ang), r * math.sin(ang)))
    gear = extrude(make_face(Polyline(*pts, close=True)), 0.35 * t)
    body = Cylinder(r_root, t, align=mn) + Location((0, 0, t - 0.35 * t)) * gear
    body -= Location((0, 0, t - 0.25 * t)) * (Cylinder(0.42 * d, 0.25 * t, align=mn) - Cylinder(0.26 * d, 0.25 * t, align=mn))  # clutch face recess
    for i in range(6):  # lightening holes
        a = 2 * math.pi * (i + 0.5) / 6
        body -= Location((0.34 * d * math.cos(a), 0.34 * d * math.sin(a), 0)) * Cylinder(0.045 * d, t, align=mn)
    body -= Cylinder(0.08 * d, t, align=mn)  # pilot bore
    for holes in flywheel_holes(v).values():
        body = drill(body, holes)
    return body


def flywheel_bbox(v: Values):
    d, t, *_ = _flywheel(v)
    return d, d, t


def piston_pin_frames(v: Values):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])}


def piston_pin_gen(v: Values):
    from build123d import Cylinder

    d = float(v["diameter_mm"])
    length = float(v["length_mm"])
    return Cylinder(d / 2, length) - Cylinder(0.3 * d, length)


def piston_pin_bbox(v: Values):
    d = float(v["diameter_mm"])
    return d, d, float(v["length_mm"])


# ---- what each part takes from the part it mates with ---------------------------------------

def _copy(name):
    return lambda s: s.get(name)


INHERIT: dict[str, list[tuple[str, dict[str, Any]]]] = {
    "cylinder_head": [("engine_block", {k: _copy(k) for k in ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm", "end_wall_mm", "head_bolt_size")})],
    "main_bearing_cap": [("engine_block", {k: _copy(k) for k in BLOCK_SHARED})],
    "oil_pan": [("engine_block", {k: _copy(k) for k in BLOCK_SHARED})],
    "valve_cover": [("cylinder_head", {k: _copy(k) for k in ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm", "end_wall_mm",
                                                               "height_mm", "cam_diameter_mm", "cover_bolt_size")})],
    "camshaft": [("cylinder_head", {
        "diameter_mm": lambda s: s.get("cam_diameter_mm") or (0.3 * float(s["bore_diameter_mm"]) if s.get("bore_diameter_mm") else None),
        "lobe_count": lambda s: 2 * int(s["cylinders"]) if s.get("cylinders") else None,
        "lobe_spacing_mm": lambda s: float(s["bore_spacing_mm"]) / 2 if s.get("bore_spacing_mm") else None,
        "length_mm": lambda s: 2 * (layout(s).length / 2 - 16) if all(s.get(k) for k in ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm")) else None,
    })],
    "crankshaft": [("engine_block", {"cylinders": _copy("cylinders"), "cylinder_spacing_mm": _copy("bore_spacing_mm")})],
    "engine_block": [("cylinder_head", {"cam_towers": lambda s: "no"}), ("crankshaft", {
        "main_bearing_diameter_mm": lambda s: round(float(s["main_diameter_mm"]) + 0.5, 2) if s.get("main_diameter_mm") else None,
        # the rod big end (about 1.7 x pin diameter across) swings at the crank throw: keep 5 mm clear
        "crankcase_radius_mm": lambda s: round(float(s["stroke_mm"]) / 2 + 0.85 * (float(s["pin_diameter_mm"]) + 0.5) + 5, 1)
        if s.get("stroke_mm") and s.get("pin_diameter_mm") else None,
        # bulkheads sit between the throws (rod journal plus two webs), with 2 mm each side
        "bulkhead_width_mm": lambda s: _bulkhead_width(s) if s.get("cylinder_spacing_mm") else None,
    })],
    "flywheel": [("crankshaft", {
        "bolt_size": lambda s: crank_flange_bolts(s)[0] if _crank_ready(s) else None,
        "bolt_count": lambda s: crank_flange_bolts(s)[1] if _crank_ready(s) else None,
        "bolt_circle_diameter_mm": lambda s: round(crank_flange_bolts(s)[2], 2) if _crank_ready(s) else None,
    })],
    "connecting_rod": [("crankshaft", {
        "big_end_diameter_mm": lambda s: round(float(s["pin_diameter_mm"]) + 0.5, 2) if s.get("pin_diameter_mm") else None,
        "center_distance_mm": lambda s: round(1.7 * float(s["stroke_mm"])) if s.get("stroke_mm") else None,  # rod/stroke ratio 1.7
    }), ("piston", {
        "small_end_diameter_mm": lambda s: s.get("pin_diameter_mm"),
        "thickness_mm": lambda s: s.get("pin_diameter_mm"),
    })],
    "piston_pin": [("piston", {
        "diameter_mm": lambda s: round(float(s["pin_diameter_mm"]) - 0.05, 2) if s.get("pin_diameter_mm") else None,
        "length_mm": lambda s: round(0.82 * float(s["diameter_mm"]), 1) if s.get("diameter_mm") else None,
    })],
}


def _bulkhead_width(s: Values) -> float:
    spacing = float(s["cylinder_spacing_mm"])
    throw = 0.4 * spacing + 2 * val(s, "web_thickness_mm", 0.15 * spacing)
    return round(max(4.0, min(0.25 * spacing, spacing - throw - 4)), 1)


# Tapped holes whose depth is a free param (the crank flange); other tapped holes are sized from d.
TAPPED_DEPTH_PARAMS: dict[tuple[str, str], str] = {("crankshaft", "flywheel_holes"): "flange_thickness_mm"}

# Axes whose positions the engine layout fixes (cam and crank axes): a part mated onto one sits where
# the layout puts it, so a model offset along the axis would only push it through an end wall.
LAYOUT_AXES = {("cylinder_head", "cam_axes"), ("engine_block", "crank_axis")}

# Mounting faces with one correct partner: a mate the model put on another part is moved onto it.
MOUNT_FACES: dict[tuple[str, str], tuple[str, str]] = {
    ("oil_pan", "top"): ("engine_block", "bottom"),
    ("cylinder_head", "bottom"): ("engine_block", "top"),
    ("valve_cover", "bottom"): ("cylinder_head", "top"),
    ("main_bearing_cap", "top"): ("engine_block", "main_caps"),
}

# Families that copy the layout of the part they bolt onto: a stated value that differs is a conflict.
LAYOUT_CLONES = {"cylinder_head", "valve_cover", "main_bearing_cap", "oil_pan"}

# Bolted joints: the clearance holes of one family and the tapped holes they line up with in the
# family it bolts onto. A bolt the model mated to only one side is completed to the other.
THREAD_PARTNERS: dict[tuple[str, str], tuple[str, str]] = {
    ("main_bearing_cap", "bolt_holes"): ("engine_block", "main_cap_holes"),
    ("oil_pan", "bolt_holes"): ("engine_block", "pan_holes"),
    ("cylinder_head", "head_bolt_holes"): ("engine_block", "head_bolt_holes"),
    ("valve_cover", "bolt_holes"): ("cylinder_head", "cover_holes"),
    ("flywheel", "bolt_holes"): ("crankshaft", "flywheel_holes"),
}

# Typed hole interface -> the param that sets its thread size; a screw fastened to the interface sets it.
BOLT_SIZE_PARAMS: dict[str, dict[str, str]] = {
    "engine_block": {"head_bolt_holes": "head_bolt_size", "main_cap_holes": "main_cap_bolt_size", "pan_holes": "pan_bolt_size"},
    "crankshaft": {"flywheel_holes": "flywheel_bolt_size"},
    "cylinder_head": {"head_bolt_holes": "head_bolt_size", "cover_holes": "cover_bolt_size"},
    "valve_cover": {"bolt_holes": "cover_bolt_size"},
    "main_bearing_cap": {"bolt_holes": "main_cap_bolt_size"},
    "oil_pan": {"bolt_holes": "pan_bolt_size"},
    "flywheel": {"bolt_holes": "bolt_size"},
}


def _crank_ready(s: Values) -> bool:
    return all(s.get(k) for k in ("cylinders", "cylinder_spacing_mm", "stroke_mm", "main_diameter_mm"))


def specs(P, Mechanism) -> dict[str, Any]:
    engine_block_params = [
        P("cylinders", "缸数", None, "int", required=True), P("bore_diameter_mm", "缸径", required=True),
        P("bore_spacing_mm", "缸心距", required=True), P("deck_height_mm", "缸体高度", required=True), P("width_mm", "宽度", required=True),
        P("crankcase_radius_mm", "曲轴箱半径"), P("cam_height_mm", "凸轮轴高于缸顶"), P("main_bearing_diameter_mm", "主轴承座孔径"),
        P("bulkhead_width_mm", "主轴承隔板宽"), P("end_wall_mm", "端壁厚"),
        P("head_bolt_size", "缸盖螺栓规格", None, "str"), P("main_cap_bolt_size", "主轴承盖螺栓规格", None, "str"),
        P("pan_bolt_size", "油底壳螺栓规格", None, "str"),
        P("cam_towers", "缸体凸轮轴座", None, "str", default="yes", choices=("yes", "no")),
        P("main_caps", "主轴承盖/油底壳螺孔", None, "str", default="yes", choices=("yes", "no")),
    ]
    inherited = lambda *names: [P(n, n, None if n.endswith("_size") or n == "cylinders" else "mm",  # noqa: E731 - local spec builder
                                  "str" if n.endswith("_size") else ("int" if n == "cylinders" else "num"),
                                  required=n in ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm")) for n in names]
    return {
        "engine_block": Mechanism("Inline engine block with main bearing bulkheads", engine_block_params,
                                  engine_block_frames, engine_block_gen, engine_block_bbox,
                                  "crank_axis (along +X at z=0), bores, main_caps (one bottom frame per bulkhead), top/bottom faces; "
                                  "head_bolt_holes, main_cap_holes, pan_holes (tapped). Set cam_towers=no when a cylinder_head carries the cams",
                                  holes=engine_block_holes, hole_names=("head_bolt_holes", "main_cap_holes", "pan_holes")),
        "crankshaft": Mechanism("Crankshaft with counterweights, nose and flywheel flange", [
            P("cylinders", "缸数", None, "int", required=True), P("cylinder_spacing_mm", "缸心距", required=True),
            P("stroke_mm", "行程", required=True), P("main_diameter_mm", "主轴颈直径", required=True),
            P("pin_diameter_mm", "连杆轴颈直径", required=True), P("web_thickness_mm", "曲柄臂厚"),
            P("nose_length_mm", "前端轴伸"), P("tail_length_mm", "后端轴伸"), P("flange_diameter_mm", "飞轮法兰直径"),
            P("flange_thickness_mm", "飞轮法兰厚"), P("flywheel_bolt_size", "飞轮螺栓规格", None, "str"), P("flywheel_bolt_count", "飞轮螺栓数", None, "int")],
            crankshaft_frames, crankshaft_gen, crankshaft_bbox,
            "axis (centre), crank_pins (one frame per cylinder, x = crank up), flange (rear face, mate a flywheel mount), nose, flywheel_holes (tapped)",
            holes=crankshaft_holes, hole_names=("flywheel_holes",)),
        "cylinder_head": Mechanism("DOHC cylinder head", [
            *inherited("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm", "end_wall_mm", "head_bolt_size"),
            P("height_mm", "缸盖高度"), P("cam_diameter_mm", "凸轮轴径"), P("cover_bolt_size", "气门室盖螺栓规格", None, "str")],
            cylinder_head_frames, cylinder_head_gen, cylinder_head_bbox,
            "bottom (mate coincident to the block top), top, cam_axes (2 frames: mate a qty-2 camshaft revolute), "
            "head_bolt_holes (counterbored, same layout as the block's), cover_holes (tapped). Block sizes are inherited from the mated block",
            holes=cylinder_head_holes, hole_names=("head_bolt_holes", "cover_holes")),
        "valve_cover": Mechanism("Valve cover", [
            *inherited("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm", "end_wall_mm"),
            P("height_mm", "缸盖高度"), P("cam_diameter_mm", "凸轮轴径"), P("cover_bolt_size", "螺栓规格", None, "str"),
            P("flange_thickness_mm", "法兰厚"), P("wall_mm", "壁厚")],
            valve_cover_frames, valve_cover_gen, valve_cover_bbox,
            "bottom (mate coincident to the head top), top, bolt_holes (clearance). Sizes are inherited from the mated head",
            holes=valve_cover_holes, hole_names=("bolt_holes",)),
        "main_bearing_cap": Mechanism("Main bearing cap", [
            *inherited(*BLOCK_SHARED)],
            main_bearing_cap_frames, main_bearing_cap_gen, main_bearing_cap_bbox,
            "top (mate a qty-(cylinders+1) cap coincident to the block's main_caps), bolt_holes (clearance, bolts from below). Sizes come from the block",
            holes=main_bearing_cap_holes, hole_names=("bolt_holes",)),
        "oil_pan": Mechanism("Oil pan (sump)", [
            *inherited(*BLOCK_SHARED), P("depth_mm", "深度"), P("flange_thickness_mm", "法兰厚"), P("wall_mm", "壁厚")],
            oil_pan_frames, oil_pan_gen, oil_pan_bbox,
            "top (mate coincident to the block bottom), bottom, drain, bolt_holes (clearance, bolts from below). Sizes come from the block",
            holes=oil_pan_holes, hole_names=("bolt_holes",)),
        "flywheel": Mechanism("Flywheel with ring gear", [
            P("diameter_mm", "外径", required=True), P("thickness_mm", "厚度"), P("bolt_size", "螺栓规格", None, "str"),
            P("bolt_count", "螺栓数", None, "int"), P("bolt_circle_diameter_mm", "螺栓分布圆直径")],
            flywheel_frames, flywheel_gen, flywheel_bbox,
            "mount (mate coincident to the crank flange), face, axis, bolt_holes (clearance; the bolt layout comes from the crank)",
            holes=flywheel_holes, hole_names=("bolt_holes",)),
        "piston_pin": Mechanism("Piston pin (hollow)", [
            P("diameter_mm", "直径", required=True), P("length_mm", "长度", required=True)],
            piston_pin_frames, piston_pin_gen, piston_pin_bbox, "axis (centre): mate coaxial to a piston's pin; sizes come from the piston"),
    }


__all__ = ["BOLT_SIZE_PARAMS", "HoleSet", "INHERIT", "LAYOUT_CLONES", "TAPPED_DEPTH_PARAMS", "THREAD_PARTNERS", "layout", "specs"]
