"""Planar mechanism concept models; all shaft axes are parallel to Z."""

import math

from . import library
from .mechanisms import Frame, PX, UP


def axis(x=0, y=0, z=0):
    return "axis", [Frame((x, y, z), UP, PX)]


def geneva_data(v):
    a = v["center_distance_mm"]
    row = next(r for r in library.rows("Geneva ratios") if r["slots"] == v["slots"])
    return a, a * row["lambda"], a * row["zeta"]


def geneva(v):
    from build123d import Box, Compound, Cylinder, Pos, Rot

    a, r, R = geneva_data(v)
    t, pin = v["thickness_mm"], v["pin_radius_mm"]
    wheel = Cylinder(R, t)
    bottom = a - r - pin * 1.05
    for i in range(int(v["slots"])):
        wheel -= (
            Rot(0, 0, 360 * i / v["slots"])
            * Pos((R + bottom) / 2 + pin / 2, 0, 0)
            * Box(R - bottom + pin, 2.1 * pin, t * 2)
        )
    driver = Pos(a, 0, -t) * Cylinder(r + pin, t) + Pos(a - r, 0, 0) * Cylinder(pin, t)
    return Compound(children=[wheel, driver])


def geneva_conflicts(v):
    options = [r["slots"] for r in library.rows("Geneva ratios")]
    if v.get("slots") is not None and v["slots"] not in options:
        return [("slots", "Choose a count printed in table 4-2-70", [(str(n), str(n), n == 4) for n in options])]
    if all(v.get(k) for k in ("slots", "center_distance_mm", "pin_radius_mm")):
        a, r, _ = geneva_data(v)
        pin = 1.05 * v["pin_radius_mm"]
        if pin >= (a - r - pin) * math.tan(math.pi / v["slots"]):
            return [("pin_radius_mm", "Slots must leave material between their roots", [])]
    return []


def cam_state(v, theta):
    """Pitch radius and its derivative w.r.t. cam angle (radians), table 4-2-23."""
    rise = math.radians(v["rise_deg"])
    ret = math.radians(v["return_deg"])
    theta %= 2 * math.pi
    if theta <= rise:
        u, rate = theta / rise, 1 / rise
    elif theta >= 2 * math.pi - ret:
        u, rate = (2 * math.pi - theta) / ret, -1 / ret
    else:
        u, rate = 1, 0
    lift = v["lift_mm"]
    s = 2 * u * u if u <= 0.5 else 1 - 2 * (1 - u) ** 2
    return v["base_radius_mm"] + v["roller_radius_mm"] + lift * s, 4 * lift * min(u, 1 - u) * rate


def cam_conflicts(v):
    for k in ("rise_deg", "return_deg", "pressure_limit_deg"):
        if v.get(k) is not None and v[k] <= 0:
            return [(k, "Angle must be positive", [])]
    if (v.get("rise_deg") or 0) + (v.get("return_deg") or 0) > 360:
        return [("return_deg", "Rise and return must total at most 360 degrees", [])]
    return []


def cam(v):
    from build123d import Compound, Cylinder, Polygon, Pos, extrude

    rr, t = v["roller_radius_mm"], v["thickness_mm"]
    pts = []
    for i in range(360):
        angle = math.radians(i)
        r, dr = cam_state(v, angle)
        c, s = math.cos(angle), math.sin(angle)
        norm = math.hypot(r, dr)
        pts.append((r * c - rr * (r * c + dr * s) / norm, r * s - rr * (r * s - dr * c) / norm))
    body = extrude(Polygon(*pts, align=None), amount=t)
    roller = Pos(v["base_radius_mm"] + rr, 0, t / 2) * Cylinder(rr, t)
    return Compound(children=[body, roller])


def link_lengths(v):
    return tuple(v[k + "_mm"] for k in ("ground", "crank", "coupler", "rocker"))


def pivots(v):
    g, c, l, r = link_lengths(v)
    # Upper intersection with the input crank pointing along +Y.
    d = math.hypot(g, c)
    x = (l * l - r * r + d * d) / (2 * d)
    y = math.sqrt(max(0, l * l - x * x))
    return [(0, 0), (0, c), ((g * x + c * y) / d, c + (-c * x + g * y) / d), (g, 0)]


def four_bar(v):
    from build123d import Compound, Cylinder, Pos, Rot, SlotCenterToCenter, extrude

    t, w, pin = v["thickness_mm"], v["link_width_mm"], v["pin_diameter_mm"] / 2
    bars, pins = [], []
    points = pivots(v)
    for i, ((x, y), (u, s)) in enumerate(zip(points, points[1:] + points[:1])):
        z = (i % 2) * t
        bar = (
            Pos((x + u) / 2, (y + s) / 2, z)
            * Rot(0, 0, math.degrees(math.atan2(s - y, u - x)))
            * extrude(SlotCenterToCenter(math.hypot(x - u, y - s), w), amount=t)
        )
        for a, b in ((x, y), (u, s)):
            bar -= Pos(a, b, z + t / 2) * Cylinder(pin, t * 2)
        bars.append(bar)
        pins.append(Pos(x, y, t) * Cylinder(pin, 2 * t))
    return Compound(children=bars + pins)


def link_conflicts(v):
    if all(v.get(k + "_mm") for k in ("ground", "crank", "coupler", "rocker")):
        g, c, l, r = link_lengths(v)
        if not abs(l - r) < math.hypot(c, g) < l + r:
            return [("coupler_mm", "Links cannot close at the displayed 90-degree input pose", [])]
    if v.get("pin_diameter_mm") and v.get("link_width_mm") and v["pin_diameter_mm"] >= v["link_width_mm"]:
        return [("link_width_mm", "Link width must exceed pin diameter", [])]
    return []


def motion_checks(family, v, shape):
    if family == "geneva":
        wheel = shape.children[0]
        _, _, R = geneva_data(v)
        n = int(v["slots"])
        radius = R - 0.1 * v["pin_radius_mm"]
        samples = [
            wheel.is_inside((radius * math.cos(i * math.pi / n), radius * math.sin(i * math.pi / n), 0))
            for i in range(2 * n)
        ]
        yield "slot_count", samples == [False, True] * n, f"Probe {n} slot mouths and the lands between them"
    if family == "cam_follower":
        angles = [math.atan2(abs(dr), r) for r, dr in (cam_state(v, math.radians(i / 10)) for i in range(3600))]
        maximum = math.degrees(max(angles))
        yield (
            "pressure_angle_limit",
            maximum <= v["pressure_limit_deg"],
            f"Sampled at 0.1 deg: max pressure angle {maximum:.3f} deg",
        )
    if family == "four_bar":
        from build123d import GeomType

        pins = shape.children[4:]
        pin_radii = [face.radius for pin in pins for face in pin.faces() if face.geom_type == GeomType.CYLINDER]
        bore_radii = [
            face.radius
            for bar in shape.children[:4]
            for face in bar.faces()
            if face.geom_type == GeomType.CYLINDER and face.radius < v["link_width_mm"] / 2 - 1e-7
        ]
        radius = v["pin_diameter_mm"] / 2
        matches = (
            len(pin_radii) == 4 and len(bore_radii) == 8 and all(abs(r - radius) < 1e-6 for r in pin_radii + bore_radii)
        )
        yield (
            "pins_match_holes",
            matches,
            f"{len(pin_radii)} cylindrical pins and {len(bore_radii)} bores; nominal diameter {2 * radius:g} mm",
        )
        g, c, l, r = link_lengths(v)
        s, p, q, b = sorted((g, c, l, r))
        crank = s + b <= p + q and abs(g - c) >= abs(l - r) and g + c <= l + r
        yield (
            "grashof_crank",
            crank,
            f"Shortest + longest = {s + b:g}; others = {p + q:g}; input closure range {abs(g - c):g}..{g + c:g} mm",
        )
        if crank and c < l and c < g:
            angles = [
                math.degrees(math.acos(max(-1, min(1, (x * x - g * g - r * r) / (2 * g * r))))) for x in (l + c, l - c)
            ]
            yield "rocker_limits", True, f"Upper branch, rocker from +X: {angles[0]:.3f}..{angles[1]:.3f} deg"


def specs(P, M):
    def dims(*keys):
        return [P(k, k.replace("_", " "), "deg" if k.endswith("_deg") else "mm", required=True) for k in keys]

    t = "thickness_mm"
    return {
        "geneva": M(
            "External Geneva mechanism",
            [P("slots", "Slot count", None, "int", required=True), *dims("center_distance_mm", "pin_radius_mm", t)],
            lambda v: {"wheel_axis": axis(), "driver_axis": axis(v["center_distance_mm"])},
            geneva,
            lambda v: (None, None, 2 * v[t]),
            "Single-pin engagement pose. Rectangular slots with 5% lateral clearance; no dwell lock, hubs or shaft holes.",
            conflicts=geneva_conflicts,
        ),
        "cam_follower": M(
            "Radial roller cam",
            dims("base_radius_mm", "lift_mm", "rise_deg", "return_deg", "roller_radius_mm", "pressure_limit_deg", t),
            lambda v: {"cam_axis": axis(), "roller_axis": axis(v["base_radius_mm"] + v["roller_radius_mm"])},
            cam,
            lambda v: (None, None, v[t]),
            "Equal acceleration/deceleration, high dwell then return; 1-degree polygonal envelope, roller without guide or stem.",
            conflicts=cam_conflicts,
        ),
        "four_bar": M(
            "Planar four-bar linkage",
            dims("ground_mm", "crank_mm", "coupler_mm", "rocker_mm", "pin_diameter_mm", "link_width_mm", t),
            lambda v: {
                k: axis(*p) for k, p in zip(("input_axis", "crank_pin", "rocker_pin", "output_axis"), pivots(v))
            },
            four_bar,
            lambda v: (None, None, 2 * v[t]),
            "Four bored flat links and four plain pins at a 90-degree crank pose; no retaining rings or grooves.",
            conflicts=link_conflicts,
        ),
    }
