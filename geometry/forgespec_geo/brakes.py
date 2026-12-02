"""Brake mounting interfaces and a static, engaged rectangular jaw clutch."""

import math

from . import keyways, library
from .mechanisms import DOWN, Frame, PX, UP

DISC = ("QPZ5-3", "QPBZ12-3", "QPWZ8-2")


def disc_row(v):
    model = v["designation"]
    return library.get(model + " mounting", model)


def shoe_row():
    return library.get("YWZ4 drum brake", "YWZ4-200/E23")


def bolt_positions(r):
    for i in range(r["holes"]):
        a = math.tau * i / r["holes"]
        yield r["K"] / 2 * math.cos(a), r["K"] / 2 * math.sin(a)


def ring(outer, inner, h, z=0):
    from build123d import Cylinder, Pos

    return Pos(0, 0, z + h / 2) * (Cylinder(outer / 2, h) - Cylinder(inner / 2, h))


def disc(v):
    from build123d import Compound, Cylinder, Pos

    r = disc_row(v)
    flange = ring(r["D"], r["pilot"], r["b"])
    for x, y in bolt_positions(r):
        flange -= Pos(x, y, r["b"] / 2) * Cylinder(r["hole_mm"] / 2, r["b"])
    return Compound(children=[flange, ring(r["hub"], r["bore_mm"], r["L"], r["setback"])])


def sector(outer, inner, h, angle):
    from build123d import Axis, Face, Wire, revolve

    face = Face(Wire.make_polygon([(inner, 0, 0), (outer, 0, 0), (outer, 0, h), (inner, 0, h)], close=True))
    return revolve(face, Axis.Z, angle)


def jaw_dims(v):
    r = library.get("Rectangular jaw ratios", "rectangular")
    # A concept at the lower OD/height and upper ID limits, not a catalogue clutch.
    od = v["bore_mm"] * r["od_min"]
    inner = od * r["id_max"]
    return od, inner, (od - inner) / 2 * r["height_min"], r["root_clearance_mm"], 180 / v["teeth"] - r["angle_min_deg"]


def jaw(v):
    from build123d import Box, Compound, Pos, Rot

    od, inner, h, clearance, angle = jaw_dims(v)
    t, d, n = v["hub_length_mm"], v["bore_mm"], int(v["teeth"])
    pitch = 360 / n
    fixed = ring(od, d, t, -t)
    sliding = keyways.cut(ring(od, d, t, h + clearance), d, h + clearance, t)
    tooth = sector(od / 2, inner / 2, h, angle)
    for i in range(n):
        fixed += Rot(Z=i * pitch) * tooth
        sliding += Pos(0, 0, clearance) * Rot(Z=(i + 0.5) * pitch) * tooth
    k = keyways.row(d)
    key = Pos(d / 2 - k["t1"] + k["h"] / 2, 0, h + clearance + t / 2) * Box(k["h"], k["b"], t)
    return Compound(children=[fixed, sliding, key])


def shoe(v):
    from build123d import Box, Circle, Compound, Cylinder, Helix, Plane, Pos, Rot, sweep

    r = shoe_row()
    rad, z, width, stock = r["D"] / 2, r["h1"], r["b"], v["stock_mm"]
    arc = v["shoe_angle_deg"]
    w = library.get("Brake wheel 200", "200-Y30")
    rim = ring(w["D"], w["D1"], w["B"], -w["B"] / 2)
    web = ring(w["D1"], w["bore_mm"], w["web"], -w["web"] / 2)
    for i in range(w["holes"]):
        a = math.tau * i / w["holes"]
        web -= Pos(w["D2"] / 2 * math.cos(a), w["D2"] / 2 * math.sin(a), 0) * Cylinder(w["d2"] / 2, w["web"])
    hub = ring(w["d1"], w["bore_mm"], w["L"], w["web"] / 2 - w["L"])
    wheel = Pos(0, 0, z) * Rot(X=90) * (rim + web + hub)
    pad = sector(rad + stock, rad, width, arc)
    shoes = [Pos(0, width / 2, z) * Rot(X=90) * Rot(Z=a - arc / 2) * pad for a in (0, 180)]
    base = Pos(0, 0, r["n"] / 2) * Box(r["G1"] + r["G2"], r["F"], r["n"])
    arms = [
        Pos(sign * (rad + 1.5 * stock), 0, (r["H"] + r["n"]) / 2) * Box(stock, stock, r["H"] - r["n"])
        for sign in (-1, 1)
    ]
    # A spring between the arms; wire and mean diameter are an independent checked spring row.
    s = library.get("Helical spring calculation", "2x16")
    wire, mean = s["d"], s["D"]
    span = 2 * (rad + stock) - wire
    path = Helix(span / v["spring_turns"], span, mean / 2)
    spring = sweep(Plane(origin=path @ 0, z_dir=path % 0) * Circle(wire / 2), path=path, is_frenet=True)
    spring = Pos(-span / 2, 0, r["H"] - (mean + wire) / 2) * Rot(Y=90) * spring
    ed = library.get("Ed thruster pins", r["thruster"])
    x, pitch = v["thruster_x_mm"], ed["pin_pitch"]
    low = r["n"] + ed["lower_end"]
    mid = Pos(x, 0, low + pitch / 2)
    body_height = pitch - 2 * (ed["lower_end"] + ed["upper_end"])
    actuator = mid * Cylinder(2 * stock, body_height)
    half_gap = ed["fork_gap"] / 2
    for side in (-1, 1):
        ear = (ed["lower_width"] - ed["fork_gap"]) / 2
        center = Pos(x, side * (half_gap + ear / 2), low)
        lug = (
            center
            * Pos(0, 0, pitch / 8 - ed["lower_end"] / 2)
            * Box(2 * ed["lower_end"], ear, pitch / 4 + ed["lower_end"])
        )
        actuator += lug - center * Rot(X=90) * Cylinder(ed["lower_pin"] / 2, ear)
    center = Pos(x, 0, low + pitch)
    lug = (
        center
        * Pos(0, 0, ed["upper_end"] / 2 - pitch / 8)
        * Box(2 * ed["upper_end"], ed["upper_width"], pitch / 4 + ed["upper_end"])
    )
    actuator += lug - center * Rot(X=90) * Cylinder(ed["upper_pin"] / 2, ed["upper_width"])
    base += Pos(x / 2, 0, r["n"] / 2) * Box(x + 2 * ed["lower_end"], ed["lower_width"], r["n"])
    for x in (-r["K"], r["K"]):
        for y in (-r["i"] / 2, r["i"] / 2):
            base -= Pos(x, y, r["n"] / 2) * Cylinder(r["d"] / 2, r["n"])
    return Compound(children=[wheel, *shoes, base, *arms, spring, actuator])


def conflicts(family, v):
    def choose(k, options):
        return [(k, "Choose a reviewed value", [(str(x), str(x), i == 0) for i, x in enumerate(options)])]

    if family == "disc_brake" and v.get("designation"):
        if v["designation"] not in DISC:
            return choose("designation", DISC)
        d = disc_row(v)["bore_mm"]
        if v.get("bore_mm") not in (None, d):
            return choose("bore_mm", [d])
    if family == "shoe_brake":
        r = shoe_row()
        if v.get("diameter_mm") not in (None, r["D"]):
            return choose("diameter_mm", [r["D"]])
        if "shoe_angle_deg" in v and not 0 < v["shoe_angle_deg"] < 180:
            return [("shoe_angle_deg", "Opposed sectors must be narrower than 180 degrees", [])]
        ed = library.get("Ed thruster pins", r["thruster"])
        if "stock_mm" in v and not ed["fork_gap"] / 4 < v["stock_mm"] <= r["F"] / 4:
            return [("stock_mm", "Body must span the fork gap and fit the base width", [])]
        if (
            "thruster_x_mm" in v
            and "stock_mm" in v
            and v["thruster_x_mm"] <= r["D"] / 2 + 2 * v["stock_mm"] + max(2 * v["stock_mm"], ed["lower_end"])
        ):
            return [("thruster_x_mm", "Place the thruster beyond the right arm", [])]
        if v.get("spring_turns", 1) <= 0 or v.get("spring_turns", 1) * 2 >= r["D"] + 2 * v.get("stock_mm", 0) - 2:
            return [("spring_turns", "Spring pitch must exceed the wire diameter", [])]
    if family == "jaw_clutch":
        if v.get("bore_mm") not in (None, 40):
            return choose("bore_mm", [40])
        if v.get("teeth") not in (None, 5):
            return choose("teeth", [5])
        if v.get("hub_length_mm", 1) <= 0:
            return [("hub_length_mm", "Provide a positive hub length", [])]
    return []


def part_checks(family, v, shape):
    if family == "shoe_brake":
        wheel, right, left, *_ = shape.children
        yield (
            "shoe_contacts_wheel",
            all(wheel.distance_to(s) < 1e-5 for s in (right, left)),
            "Both shoes touch the closed wheel",
        )
    elif family == "jaw_clutch":
        fixed, sliding, key = shape.children
        od, inner, h, clearance, angle = jaw_dims(v)
        radius = (od + inner) / 4

        def point(a):
            return (radius * math.cos(math.radians(a)), radius * math.sin(math.radians(a)), (h + clearance) / 2)

        ok = True
        for i in range(int(v["teeth"])):
            for side, other, phase in [(fixed, sliding, 0), (sliding, fixed, 180 / v["teeth"])]:
                p = point(i * 360 / v["teeth"] + phase + angle / 2)
                ok &= side.is_inside(p) and not other.is_inside(p)
        yield "teeth_mesh", ok, "Alternating teeth share an axial engagement band"
        k = keyways.row(v["bore_mm"])
        z = h + clearance + v["hub_length_mm"] / 2
        x = v["bore_mm"] / 2 + (k["h"] - k["t1"]) / 2
        ok = (
            key.is_inside((x, 0, z))
            and not sliding.is_inside((x, 0, z))
            and sliding.is_inside((x, k["b"] / 2 + 0.1, z))
        )
        yield "guide_key", ok, "Guide key occupies the moving hub slot with material beside it"
    else:
        flange, hub = shape.children
        r = disc_row(v)
        ok = (
            all(not flange.is_inside((x, y, r["b"] / 2)) for x, y in bolt_positions(r))
            and not hub.is_inside((r["bore_mm"] / 2 - 0.1, 0, r["setback"] + r["L"] / 2))
            and hub.is_inside((r["bore_mm"] / 2 + 0.1, 0, r["setback"] + r["L"] / 2))
        )
        yield "mounting_pattern", ok, "Bore and mounting bolt axes are clear"


def specs(P, M):
    def axis(origin=(0, 0, 0), z=UP, x=PX):
        return ("axis", [Frame(origin, z, x)])

    def disc_frames(v):
        r = disc_row(v)
        return {
            "shaft": axis((0, 0, r["setback"])),
            "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "mount_holes": ("hole", [Frame((x, y, 0), UP, PX) for x, y in bolt_positions(r)]),
        }

    def jaw_bbox(v):
        od, _, h, c, _ = jaw_dims(v)
        return od, od, 2 * v["hub_length_mm"] + h + c

    def make(family, params, frames, gen, bbox, desc):
        return M(family, params, frames, gen, bbox, desc, conflicts=lambda v: conflicts(family, v))

    return {
        "disc_brake": make(
            "disc_brake",
            [P("designation", "Brake marking", None, "str", required=True), P("bore_mm", "Marking example bore")],
            disc_frames,
            disc,
            lambda v: (disc_row(v)["D"], disc_row(v)["D"], disc_row(v)["setback"] + disc_row(v)["L"]),
            "Mounting flange and hub only; no plate pack or actuator.",
        ),
        "jaw_clutch": make(
            "jaw_clutch",
            [
                P("teeth", "Teeth per half", None, "int", required=True),
                P("bore_mm", "Shaft diameter", required=True),
                P("hub_length_mm", "Plain hub length", required=True),
            ],
            lambda v: {"shaft": axis(), "slide_axis": axis((0, 0, sum(jaw_dims(v)[2:4])))},
            jaw,
            jaw_bbox,
            "Rectangular jaws engaged, moving hub with guide key. No shafts or key retaining screws.",
        ),
        "shoe_brake": make(
            "shoe_brake",
            [
                P("diameter_mm", "Wheel diameter", required=True),
                P("stock_mm", "Concept shoe and arm stock", required=True),
                P("shoe_angle_deg", "Contact arc", "deg", required=True),
                P("spring_turns", "Concept coil count", None, "int", required=True),
                P("thruster_x_mm", "Thruster axis offset", required=True),
            ],
            lambda v: {
                "wheel_axis": axis((0, 0, shoe_row()["h1"]), (0, 1, 0)),
                "base": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            },
            shoe,
            lambda v: (None, None, shoe_row()["H"]),
            "Closed YWZ4-200/E23 concept with simplified thruster body; no operating linkage or force calculation.",
        ),
    }
