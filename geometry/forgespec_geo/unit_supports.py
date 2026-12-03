"""Fixed spindle and third-generation hub sections. Local bearing axes run along Z."""

from math import cos, radians, sin

from . import arrangements, keyways
from .engine import HoleSet, drill, hole_frames_of
from .mechanisms import DOWN, Frame, PX, UP


def bar(r, a, b):
    from build123d import Cylinder, Pos

    return Pos(Z=(a + b) / 2) * Cylinder(r, b - a)


def ring(ro, ri, a, b):
    return bar(ro, a, b) - bar(ri, a - 1, b + 1)


def circle(r, n, start=0):
    return [(r * cos(radians(start + 360 * i / n)), r * sin(radians(start + 360 * i / n))) for i in range(n)]


def frames(points):
    return {name: ("axis", [Frame(p, UP, PX) for p in pts]) for name, pts in points.items()}


def spindle_shell(_):
    # Front and rear cartridges enter from opposite ends. Outer rings abut the step.
    shell = ring(50, 40, 0, 42) + ring(50, 37, 42, 96) + ring(50, 31, 96, 100) + ring(50, 34, 100, 121)
    for h in cover_holes("shell").values():
        shell = drill(shell, h)
    return shell


def cover_holes(name):
    hs = {}
    for end, z, axis in [("nose", 0, UP), ("tail", 121, DOWN)]:
        if name in ("shell", end):
            hs[end] = HoleSet(
                [((x, y, z if name == "shell" else z - axis[2] * 4), axis) for x, y in circle(45, 4)],
                12 if name == "shell" else 4,
                "M5",
                "tapped" if name == "shell" else "clearance",
            )
    return hs


def cover(end):
    blank = ring(50, 37, -4, 0) if end == "nose" else ring(50, 31, 121, 125)
    return drill(blank, cover_holes(end)[end])


def spindle(_):
    from build123d import Box, Cone, Pos

    body = (
        bar(28, -28, 0)
        + bar(25, 0, 42)
        + threaded(50, 1.5, 42, 13.5)
        + bar(22.5, 55.5, 100)
        + bar(20, 100, 121)
        + bar(15, 121, 165)
    )
    body -= bar(6.2, -29, 166) + Pos(Z=-16) * Cone(13, 9, 24)
    k = keyways.row(30)
    body -= Pos(15, 0, 144) * Box(2 * k["t1"], k["b"], 32)
    body -= ring(16, 14.2, 163, 164.2)
    return body


def angle_pack(_):
    from build123d import Box, Compound, Pos, Rot, Sphere, Torus

    lay = arrangements.layout(dict(bearing="7010C", arrangement="back_to_back", spacer_mm=10, lock_nut="yes"))
    pieces = []
    for z, slope in ((8, 1), (34, -1)):
        for inner in (True, False):
            side = 1 if inner else -1
            blank = ring(30, 25, z - 8, z + 8) if inner else ring(40, 35, z - 8, z + 8)
            groove = Pos(Z=z + side * slope * 0.2 * sin(radians(15))) * Torus(
                32.5 + side * 0.2 * cos(radians(15)), 4.2
            )
            pieces.append(blank - groove)
        pieces += [Pos(x, y, z) * Sphere(4) for x, y in circle(32.5, 18)]
    parts = arrangements.gen(
        dict(bearing="7010C", arrangement="back_to_back", spacer_mm=10, lock_nut="yes")
    ).children
    # Use the reviewed spacer and tab-washer envelopes; replace the smooth nut bore by its thread.
    pieces.extend(parts[2:5])
    n = lay["nut"]
    z = lay["pair_end"] + lay["washer"]["S"]
    nut = bar(n["dk"] / 2, z, z + n["m"]) - threaded(50.15, 1.5, 42, 16.5)
    for i in range(n["slots"]):
        nut -= (
            Rot(0, 0, 360 * i / n["slots"])
            * Pos(n["dk"] / 2, 0, z + n["m"] / 2)
            * Box(2 * n["t_min"], n["h_min"], n["m"] + 1)
        )
    return Compound(children=pieces + [nut])


def rear_bearing(_):
    from build123d import Compound, Pos

    # Custom cylindrical-bore rear interface, not a sixth-edition handbook row.
    # NSK E1102m p.245 independently cross-checks the envelope only.
    inner = ring(23.5, 20, 0, 21)
    for z in (0, 10, 20):
        inner += ring(25, 20, z, z + 1)
    pieces = [inner, ring(34, 30.5, 0, 21)]
    for z, angle in ((1.25, 0), (11.25, 10)):
        pieces += [Pos(x, y, 0) * bar(3.48, z, z + 8.5) for x, y in circle(27, 18, angle)]
    return Compound(children=pieces)


def draw_collet(_):
    from build123d import Box, Cone, Pos, Rot

    # The head is integral with the draw rod. Its four slots terminate before the rod.
    head = Pos(Z=-16) * Cone(13, 9, 24) - bar(5, -29, -4)
    for angle in (0, 90):
        head -= Rot(0, 0, angle) * Pos(Z=-20) * Box(1, 30, 18)
    return head + bar(5.8, -4, 165) + threaded(10, 1.5, 165, 18)


def threaded(d, pitch, z, length):
    from bd_warehouse.thread import IsoThread
    from build123d import Pos

    thread = IsoThread(d, pitch, length, end_finishes=("square", "chamfer"))
    return Pos(Z=z) * thread + bar(thread.min_radius, z, z + length)


def draw_nut(_):
    # Cut with a slightly enlarged copy of the screw to preserve the running clearance.
    return bar(14, 165, 177) - threaded(10.15, 1.5, 162, 24)


HUB_BOLTS = circle(60, 4)
STUDS = circle(55, 5)


def mount_holes(tapped):
    return {
        "bolts": HoleSet(
            [((x, y, 12 if tapped else -8), UP) for x, y in HUB_BOLTS],
            12 if tapped else 20,
            "M12",
            "tapped" if tapped else "clearance",
        )
    }


def races(body, inner):
    from build123d import Pos, Torus

    # Ø10 balls at 35 pitch radius; 5.2 groove radius and 0.2 offset give
    # opposed 30° contact normals. The groove centres are not the ball centres.
    for row, z in ((-1, 5), (1, 19)):
        side = 1 if inner else -1
        body -= Pos(Z=z + row * side * 0.1) * Torus(35 + side * 0.2 * cos(radians(30)), 5.2)
    return body


def outer(_):
    body = races(ring(44, 38, -7, 31), False) + ring(75, 44, 12, 24)
    return drill(body, mount_holes(True)["bolts"])


def knuckle(_):
    return drill(ring(80, 44, -8, 12), mount_holes(False)["bolts"])


def stud_seat():
    from build123d import Box, Pos

    return bar(7, 0, 12) - Pos(11, 0, 6) * Box(10, 20, 14)


def hub(_):
    from build123d import Pos, Rot

    body = ring(73, 16, 40, 52) + ring(28, 16, -7, 40) + ring(28, 16, 52, 56)
    body += ring(30, 28, -5, -3)  # Formed lip captures the separate inner race.
    body += races(ring(32, 28, 12, 29), True)
    for i, (x, y) in enumerate(STUDS):
        body -= Pos(x, y, 40) * Rot(0, 0, 72 * i) * stud_seat()
    return body


def stud(_):
    return bar(9, -3, 0) + stud_seat() + threaded(12, 1.5, 12, 22)


def encoder(_):
    from build123d import Pos, Rot, Box

    rotor = ring(37, 32, 10.5, 12)
    for i in range(32):
        rotor -= Rot(0, 0, i * 360 / 32) * Pos(36, 0, 11.25) * Box(3, 2, 3)
    return rotor


def seal(z):
    from build123d import Axis, Polyline, make_face, revolve

    outline = [(38, 0), (38, 2), (36, 2), (36, 0.7), (30, 0.7), (28, 1.8), (28, 1.5), (30, 0)]
    return revolve(make_face(Polyline(*[(r, 0, z + h) for r, h in outline], close=True)), Axis.Z)


def pulley_clip(_):
    from build123d import Box, Pos

    return ring(18, 14.2, 163, 164.2) - Pos(17, 0, 163.6) * Box(7, 3, 2)


def specs(P, M):
    root = {"datum": [(0, 0, 0)]}

    def assigned(name, title, gen, pts=None, hs=None):
        fs = frames(root | (pts or {})) | hole_frames_of(hs or {})
        if name == "unit_hub":
            fs["studs"] = ("axis", [Frame((x, y, 40), UP, (x / 55, y / 55, 0)) for x, y in STUDS])
        return name, M(
            title,
            [],
            lambda _: fs,
            gen,
            lambda _: (None, None, None),
            ", ".join(fs),
            holes=lambda _: hs or {},
            hole_names=tuple(hs or {}),
        )

    def key(_):
        from build123d import Box, Pos

        return Pos(14.5, 0, 144) * Box(7, 8, 32)

    def balls(_):
        from build123d import Compound, Pos, Sphere

        return Compound(
            children=[Pos(x, y, z) * Sphere(5) for z, a in ((5, 0), (19, 12)) for x, y in circle(35, 15, a)]
        )

    return dict(
        [
            assigned(
                "spindle_shell",
                "Spindle cartridge",
                spindle_shell,
                {"front": [(0, 0, 0)], "rear": [(0, 0, 100)]},
                cover_holes("shell"),
            ),
            assigned(
                "spindle_nose", "Front outer race retainer", lambda _: cover("nose"), hs=cover_holes("nose")
            ),
            assigned(
                "spindle_tail", "Rear outer race retainer", lambda _: cover("tail"), hs=cover_holes("tail")
            ),
            assigned("spindle_7010", "Opposed 7010C pair with threaded lock nut", angle_pack),
            assigned("spindle_rotor", "Hollow tapered spindle", spindle, {"pulley": [(0, 0, 144)]}),
            assigned("spindle_nn3008", "NN3008 two roller rows", rear_bearing),
            assigned("spindle_collet", "Slotted draw collet and rod", draw_collet),
            assigned("spindle_draw_nut", "Draw rod tension nut", draw_nut),
            assigned("spindle_key", "Pulley drive key", key),
            assigned("spindle_spacer", "Rear inner race spacer", lambda _: ring(23, 15, 121, 125)),
            assigned("spindle_clip", "Split pulley keeper", pulley_clip),
            assigned("unit_knuckle", "Knuckle mounting seat", knuckle, hs=mount_holes(False)),
            assigned("unit_outer", "Stationary flanged outer race", outer, hs=mount_holes(True)),
            assigned("unit_hub", "Rotating wheel flange and inner race", hub),
            assigned(
                "unit_inner", "Separate outboard mating race", lambda _: races(ring(32, 28, -3, 12), True)
            ),
            assigned("unit_balls", "Opposed angular contact rows", balls),
            assigned("unit_front_seal", "Outboard radial seal", lambda _: seal(29)),
            assigned("unit_rear_seal", "Inboard radial seal", lambda _: seal(-7)),
            assigned("unit_encoder", "32-slot rotating encoder ring", encoder),
            assigned("unit_stud", "M12x1.5 drive-flat wheel stud", stud),
        ]
    )
