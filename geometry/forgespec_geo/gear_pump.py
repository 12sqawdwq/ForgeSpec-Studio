"""Fixed external gear pump reference. The input shaft extends toward +Z."""

from . import gears
from .engine import HoleSet, drill, hole_frames_of
from .mechanisms import DOWN, PX, UP, Frame

CENTRES = (0, 36.16)
GEAR = dict(module_mm=3, teeth=12, face_width_mm=18, bore_diameter_mm=16)
LAYERS = {"rear": (-34, -9.05), "body": (-9.05, 9.05), "front": (9.05, 33)}
SCREWS = [(x, y) for x in (-25, 6, 61) for y in (-26, 26)]
PINS = [(-24, 12), (60, -12)]


def cyl(x, y, low, high, radius):
    from build123d import Cylinder, Pos

    return Pos(x, y, (low + high) / 2) * Cylinder(radius, high - low)


def holes(layer):
    low, high = LAYERS[layer]
    return {
        "bolts": HoleSet(
            [((x, y, high), DOWN) for x, y in SCREWS],
            18 if layer == "rear" else high - low,
            "M8",
            "tapped" if layer == "rear" else "clearance",
        ),
        "pin_holes": HoleSet([((x, y, high), DOWN) for x, y in PINS], high - low, "M6", "reamed"),
    }


def housing(layer, pin_d):
    from build123d import Box, Cone, Cylinder, Pos, Rot

    low, high = LAYERS[layer]
    p = Pos(18, 0, (low + high) / 2) * Box(104, 72, high - low)
    p = drill(p, holes(layer)["bolts"])
    for x, y in PINS:
        # Matched 1:50 bores through the stack; the pin small end is at z=-28.
        p -= Pos(x, y, (low + high) / 2) * Cone(
            pin_d / 2 + (low + 28) / 100, pin_d / 2 + (high + 28) / 100, high - low
        )
    for x in CENTRES:
        if layer == "body":
            p -= cyl(x, 0, low, high, 21.12)
        elif layer == "rear":
            p -= cyl(x, 0, -25.05, high, 11)
            p -= cyl(x, 0, -30.4, high, 8.2)
        else:
            p -= cyl(x, 0, low, 25.05, 11)
            p -= cyl(x, 0, low, high if x == 0 else 30.4, 8.2)
    if layer == "front":
        p -= cyl(0, 0, 26, 33, 15)
    if layer == "body":
        for side in (-1, 1):
            p -= Pos(18.08, 21 * side, 0) * Rot(90, 0, 0) * Cylinder(4, 30)
    return p


def rotor(driven):
    from build123d import Rot

    phase = 195 if driven else 0
    return Rot(0, 0, phase) * gears.spur_gen(GEAR) + cyl(0, 0, -30, 30 if driven else 62, 8)


def specs(P, M):
    def axes(points):
        return {
            name: ("axis", [Frame(p, DOWN if name == "lip" else UP, PX) for p in pts])
            for name, pts in points.items()
        }

    origin = {"datum": [(0, 0, 0)]}
    result = {}
    for layer in LAYERS:
        pts = dict(origin)
        if layer == "body":
            pts.update(drive=[(0, 0, 0)], idler=[(CENTRES[1], 0, 0)], pins=[(x, y, 2) for x, y in PINS])
        else:
            pts["bushes"] = [(x, 0, 17.05 if layer == "front" else -17.05) for x in CENTRES]
        if layer == "front":
            pts["lip"] = [(0, 0, 29.5)]
        hs = holes(layer)
        frames = axes(pts) | hole_frames_of(hs)
        result["pump_" + layer] = M(
            "Pump " + layer,
            [P("pin_diameter_mm", "Locating pin small end", default=6)],
            lambda _, f=frames: f,
            lambda v, k=layer: housing(k, v["pin_diameter_mm"]),
            lambda _: (None, None, None),
            ", ".join(frames),
            holes=lambda _, h=hs: h,
            hole_names=tuple(hs),
        )
    for name, gen in [
        ("drive_rotor", lambda _: rotor(False)),
        ("idler_rotor", lambda _: rotor(True)),
        ("bush", lambda _: cyl(0, 0, -8, 8, 11) - cyl(0, 0, -8, 8, 8.025)),
    ]:
        result["pump_" + name] = M(
            "Pump " + name, [], lambda _: axes(origin), gen, lambda _: (None, None, None), "datum"
        )
    return result
