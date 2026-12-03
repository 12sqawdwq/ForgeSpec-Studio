"""Custom P18 low-speed lift reference, not a catalog SWL assembly. Dimensions in mm."""

from . import gears, lead_screws
from .engine import HoleSet, drill, hole_frames_of
from .mechanisms import DOWN, Frame, UP, PX

STATIONS = (-110, 110)
SHAFT_X = 50.3
WHEEL = dict(module_mm=2, starts=1, diameter_factor=10, teeth=40, face_width_mm=15, bore_diameter_mm=30)
WORM = dict(module_mm=2, starts=1, diameter_factor=10, length_mm=32)

SADDLES = [y + side * 37 for y in STATIONS for side in (-1, 1)]


def cap_holes(cap):
    points = [(x, 0, 10) for x in (-11, 11)] if cap else [(SHAFT_X + x, y, 0) for y in SADDLES for x in (-11, 11)]
    return {"bolt_holes": HoleSet([(p, DOWN) for p in points], 10 if cap else 12, "M4", "clearance" if cap else "tapped")}


def cap(_):
    from build123d import Box, Cylinder, Pos, Rot

    blank = Pos(0, 0, 5) * Box(32, 12, 10) - Rot(90, 0, 0) * Cylinder(6.05, 14)
    return drill(blank, cap_holes(True)["bolt_holes"])


def base(_):
    from build123d import Box, Cylinder, Pos, Rot

    body = Pos(15, 0, -64) * Box(160, 336, 8)
    for y in STATIONS:
        # Integral plain radial/thrust seat for the bronze wheel-nut's lower journal.
        body += Pos(0, y, -33.75) * Cylinder(24, 52.5)
        body -= Pos(0, y, -32) * Cylinder(16.05, 84)
    for y in SADDLES:
        body += Pos(SHAFT_X, y, -30) * Box(32, 12, 60)
        body -= Pos(SHAFT_X, y, 0) * Rot(90, 0, 0) * Cylinder(6.05, 14)
    return drill(body, cap_holes(False)["bolt_holes"])


def shaft(_):
    from build123d import Cylinder, Pos, Rot

    # One shaft carries two worms of identical phase. Collars locate it axially.
    body = Pos(SHAFT_X, -10, 0) * Rot(90, 0, 0) * Cylinder(6, 350)
    worm = gears.mesh_joint("worm_wheel", WHEEL, "worm", WORM, 0) * gears.worm_gen(WORM)
    for y in STATIONS:
        body += Pos(SHAFT_X - 50, y, 0) * worm
    for y in (-156.2, 156.2):
        body += Pos(SHAFT_X, y, 0) * Rot(90, 0, 0) * Cylinder(9, 6)
    return body


def wheel_nut(_):
    from build123d import Pos

    sleeve = lead_screws.nut_generate(dict(thread="Tr20x4", length_mm=32, outer_diameter_mm=32), flank_allowance_mm=0.06)
    return gears.wheel_gen(WHEEL) + Pos(0, 0, -16) * sleeve


def table(_):
    from build123d import Box, Cylinder, Pos

    # Blind seats for two 6 mm long screw journals; welded connection (beads omitted).
    body = Pos(0, 0, 5) * Box(400, 400, 10)
    for y in STATIONS:
        body -= Pos(0, y, 3) * Cylinder(7.5, 6)
    return body


def specs(P, M):
    def datums(points):
        return {name: ("axis", [Frame(point, (0, -1, 0) if name == "input" else UP, PX)]) for name, point in points.items()}

    origin = {"datum": (0, 0, 0)}
    families = {"p18_" + name: M(title, [], lambda _, pts=points: datums(pts), gen,
                              lambda _: (None, None, None), ", ".join(points))
            for name, title, gen, points in [
                ("wormshaft", "Common shaft with two integral worms", shaft, {"input": (SHAFT_X, 0, 0)}),
                ("wheel_nut", "Bronze worm wheel with integral Tr20x4 nut", wheel_nut, origin),
                ("table", "400 mm square lift table", table, {"left_seat": (0, -110, 0)}),
            ]}
    for name, is_cap, gen in [("bed", False, base), ("cap", True, cap)]:
        frames = datums(origin if is_cap else {"input": (SHAFT_X, 0, 0), "left": (0, -110, 0), "right": (0, 110, 0)})
        if not is_cap:
            frames["saddles"] = ("axis", [Frame((SHAFT_X, y, 0), UP, PX) for y in SADDLES])
        frames.update(hole_frames_of(cap_holes(is_cap)))
        families["p18_" + name] = M("Lift bearing " + name, [], lambda _, f=frames: f, gen, lambda _: (None, None, None),
                                    ", ".join(frames), holes=lambda _, c=is_cap: cap_holes(c), hole_names=("bolt_holes",))
    return families
