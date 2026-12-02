"""Split cases for the two fixed P17 layouts; not a duty-based sizing rule.

The split is the spur shaft plane or the worm wheel plane. Wall, flange and clearance choices
use sixth-edition tables 17-1-5/6. The rectangular foundry envelope, shaft spans and port
positions are fixture choices, not dimensions of a production casting.
"""

from .engine import HoleSet, drill, hole_frames_of
from .mechanisms import DOWN, PX, UP, Frame
from .keyways import row as key_row
from .lubrication import metric

OIL_PORTS = {"gauge_thread": "M16x1.5", "drain_thread": "M16x1.5", "thickness_mm": 12}


def _layout(v):
    worm = v["layout"] == "worm"
    return (-110, 110, -155, 105, (0,)) if worm else (-75, 255, -145, 127, (0, 125))


def holes(v):
    left, right, *_ = _layout(v)
    lid = v["half"] == "lid"
    return {
        "joint_holes": HoleSet(
            [
                ((x, y, 15 if lid else 0), DOWN)
                for x in (left + 22, 54 if v["layout"] == "worm" else (left + right) / 2, right - 22)
                for y in (-73, 73)
            ],
            15 if lid else 24,
            "M12",
            "clearance" if lid else "tapped",
        )
    }


def frames(v):
    left, right, floor, roof, axes = _layout(v)
    datum = {"datum": ("axis", [Frame((0, 0, 0), UP, PX)]), **hole_frames_of(holes(v))}
    if v["half"] == "lid":
        return {**datum, "vent": ("axis", [Frame(((left + right) / 2, 0, roof), UP, PX)])}
    return {
        **datum,
        "gear_axis": ("axis", [Frame((0, 0, 0), (0, 1, 0), PX)]),
        **({"output_axis": ("axis", [Frame((125, 0, 0), (0, 1, 0), PX)])} if v.get("outer_ring_shoulders") == "spur" else {}),
        "bearings": (
            "axis",
            [Frame((x, s * (32 if v["layout"] == "worm" else 31.5), 0), (0, s, 0), PX) for x in axes for s in (-1, 1)],
        ),
        "caps": ("axis", [Frame((x, s * 46, 0), (0, s, 0), PX) for x in axes for s in (-1, 1)]),
        "gauge_port": ("axis", [Frame((left + 45, -35, floor + 47), (0, -1, 0), PX)]),
        "drain_port": ("axis", [Frame((left + 45, -35, floor + 19), (0, -1, 0), PX)]),
        **(
            {
                "worm_bearings": ("axis", [Frame((s * 105, 0, -100), (s, 0, 0), UP) for s in (-1, 1)]),
                "worm_caps": ("axis", [Frame((s * 117, 0, -100), (s, 0, 0), UP) for s in (-1, 1)]),
            }
            if v["layout"] == "worm"
            else {}
        ),
    }


def case(v):
    from build123d import Box, Cylinder, Pos, Rot

    left, right, floor, roof, axes = _layout(v)
    lid = v["half"] == "lid"
    low, high = (0, roof) if lid else (floor, 0)
    mid, span = (left + right) / 2, right - left
    wall = 9 if lid else 12
    height = high - low
    outer = Pos(mid, 0, (high + low) / 2) * Box(span, 70, height)
    flange = Pos(mid, 0, 7.5 if lid else -12) * Box(span, 182, 15 if lid else 24)
    body = outer + flange
    for x in axes:
        boss = Pos(x, 0, 0) * Rot(90, 0, 0) * Cylinder(65, 92)
        body += boss & (Pos(mid, 0, (high + low) / 2) * Box(span, 92, height))
    # The cavity opens at the parting plane, leaving the end walls as bearing supports.
    body -= Pos(mid, 0, (high + low) / 2 + (-wall / 2 if lid else wall / 2)) * Box(span - 2 * wall, 46, height - wall)
    for x in axes:
        body -= Pos(x, 0, 0) * Rot(90, 0, 0) * Cylinder(36 if v["layout"] == "spur" else 40, 184)
        for s in (-1, 1):
            body -= Pos(x, s * 53, 0) * Rot(90, 0, 0) * Cylinder(64, 14)
            if v.get("outer_ring_shoulders") == "spur" and v["layout"] == "spur":
                shoulder = Pos(x, s * 22, 0) * Rot(90, 0, 0) * (Cylinder(38, 2) - Cylinder(33, 2))
                body += shoulder & (Pos(mid, 0, (high + low) / 2) * Box(span, 92, height))
    if lid:
        body -= Pos(mid, 0, roof - wall / 2) * Cylinder(5, wall + 2)
    else:
        if v["layout"] == "worm":
            body -= Pos(0, 0, -100) * Rot(0, 90, 0) * Cylinder(27, 80)
            for s in (-1, 1):
                body += Pos(s * 107.5, 0, -100) * Rot(0, 90, 0) * Cylinder(44, 19)
                body -= Pos(s * 107.5, 0, -100) * Rot(0, 90, 0) * Cylinder(23.5, 20)
        for port, z in (("gauge_thread", floor + 47), ("drain_thread", floor + 19)):
            depth = OIL_PORTS["thickness_mm"]
            body -= (
                Pos(left + 45, -35 + depth / 2, z)
                * Rot(90, 0, 0)
                * Cylinder(metric(OIL_PORTS[port])["d"] / 2, depth + 2)
            )
    return drill(body, holes(v)["joint_holes"])


def _shaft(v):
    from build123d import Box, Pos
    from .families import generate

    d, length = v["diameter_mm"], v["length_mm"]
    key = key_row(d)
    body = generate("shaft", v)
    for z in (length / 2, length - 15):
        body -= Pos(d / 2, 0, z) * Box(2 * key["t1"], key["b"], 20)
    return body


def _shaft_frames(v):
    d, length = v["diameter_mm"], v["length_mm"]
    if d not in (35, 40):
        return {}
    floor = d / 2 - key_row(d)["t1"]
    return {
        "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
        "keys": ("axis", [Frame((floor, 0, z), PX, UP) for z in (length / 2, length - 15)]),
    }


def _key(v):
    from build123d import Align, Box

    r = key_row(v["diameter_mm"])
    return Box(20, r["b"], r["h"], align=(Align.CENTER, Align.CENTER, Align.MIN))


def _vent(v):
    """Table 17-1-12, M10x1: major-diameter thread envelope and axial vent passage."""
    from build123d import Cylinder, Pos, RegularPolygon, extrude

    body = Pos(0, 0, -4) * Cylinder(5, 8) + Pos(0, 0, 1) * Cylinder(6.5, 2)
    body += Pos(0, 0, 2) * extrude(RegularPolygon(7, 6, major_radius=False), 6)
    return body - Cylinder(1.5, 18)


def specs(P, M):
    shaft_sizes = [("35 mm", "35", True), ("40 mm", "40", False)]
    diameter = P("diameter_mm", "P17 shaft diameter", required=True, options=lambda v: shaft_sizes)

    def shaft_conflicts(v):
        if v.get("diameter_mm") not in (None, 35, 40):
            return [("diameter_mm", "The fixed P17 keyed shafts are 35 or 40 mm.", shaft_sizes)]
        if v.get("length_mm") is not None and v["length_mm"] <= 70:
            return [("length_mm", "The two 20 mm key seats must not meet.", [("200 mm", "200", True)])]
        return []

    return {
        "p17_split_case": M(
            "Fixed P17 reducer case half",
            [
                P("layout", "Gear layout", None, "str", required=True, choices=("spur", "worm")),
                P("half", "Case half", None, "str", required=True, choices=("base", "lid")),
                P("outer_ring_shoulders", "Spur fixture outer-ring shoulders", None, "str", choices=("none", "spur")),
            ],
            frames,
            case,
            lambda v: (None, None, None),
            "datum (parting plane), gear_axis, bearings, caps, gauge_port, drain_port, joint_holes",
            holes=holes,
            hole_names=("joint_holes",),
        ),
        "p17_keyed_shaft": M(
            "P17 shaft with two type B key seats",
            [diameter, P("length_mm", "Shaft length", required=True)],
            _shaft_frames,
            _shaft,
            lambda v: (v["diameter_mm"], v["diameter_mm"], v["length_mm"]),
            "axis, keys",
            conflicts=shaft_conflicts,
        ),
        "p17_key": M(
            "P17 type B key, GB/T 1096 table 6-3-19, 20 mm",
            [diameter],
            lambda v: {"seat": ("axis", [Frame((0, 0, 0), UP, PX)])},
            _key,
            lambda v: (20, key_row(v["diameter_mm"])["b"], key_row(v["diameter_mm"])["h"]),
            "seat",
            conflicts=shaft_conflicts,
        ),
        "p17_vent": M(
            "M10x1 vent plug, table 17-1-12",
            [],
            lambda v: {"seat": ("axis", [Frame((0, 0, 0), UP, PX)])},
            _vent,
            lambda v: (None, None, 16),
            "seat",
        ),
    }
