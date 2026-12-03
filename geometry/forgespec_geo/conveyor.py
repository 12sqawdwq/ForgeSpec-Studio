"""Fixed-input bench conveyor drive. X is axial, Z is up; dimensions in mm."""

from . import couplings, gears, library, mounts
from .engine import HoleSet, drill, hole_frames_of
from .mechanisms import DOWN, Frame, PX, UP

H = 132
AXES = (0, 100.15, 250.3)
JOURNALS = (38, 32, 48)
POSTS = (452, 890)
MOTOR = dict(designation="Y2-132S-4", foot_thickness_mm=12)
LT = dict(bore_diameter_mm=38, torque_Nm=40, pin_count=6)


def box(x, y, z, dx, dy, dz):
    from build123d import Box, Pos

    return Pos(x, y, z) * Box(dx, dy, dz)


def axial(x, y, z=H, up=False):
    from build123d import Plane

    return Plane(origin=(x, y, z), x_dir=UP if up else (0, 1, 0), z_dir=PX).location


def round_bar(x1, x2, y, r):
    from build123d import Cylinder

    return axial((x1 + x2) / 2, y) * Cylinder(r, x2 - x1)


def holes(name):
    motor = mounts.points(library.get(mounts.MOTOR, MOTOR["designation"]))
    case = [(x, y) for x in (205, 308) for y in (-55, 397)]
    posts = [(x, AXES[2] + dy) for x in POSTS for dy in (-46, 46)]
    groups = {
        "bed": [("feet", motor, 0), ("case", case, H), ("posts", posts, H)],
        "motor": [("feet", motor, 12)],
        "lid": [("case", case, H + 12)],
        "cap": [("posts", [(0, -46), (0, 46)], H + 12)],
    }
    return {
        key: HoleSet(
            [((x, y, z), DOWN) for x, y in pts],
            22 if name == "bed" else 12,
            "M10",
            "tapped" if name == "bed" else "clearance",
            diameter=12 if name == "motor" else None,
        )
        for key, pts, z in groups.get(name, [])
    }


def casing(top):
    # Split through all three journals: the gearshafts drop into the lower half.
    sign = 1 if top else -1
    z = H + sign * 69
    body = box(256.5, 171, z, 147, 432, 138) - box(256.5, 171, z - sign * 5, 119, 418, 138)
    for y, d in zip(AXES, JOURNALS):
        body -= round_bar(182, 331, y, d / 2 + 4)
    for y in (-55, 397):
        depth = 12 if top else 25
        body += box(256.5, y, H + sign * depth / 2, 147, 24, depth)
    return body


def bed(_):
    # Welded plate skid, risers, lower gearbox and lower drum saddles (beads omitted).
    body = box(250, 149, -173, 1380, 620, 18)
    body += box(-159, 0, -82, 230, 282, 164)
    body += box(256.5, 171, -85, 147, 432, 158) + casing(False)
    for x in POSTS:
        post = box(x, AXES[2], -16, 30, 120, 296) - round_bar(x - 16, x + 16, AXES[2], 28)
        body += post
    for group in holes("bed").values():
        body = drill(body, group)
    return body


def cap(_):
    body = box(0, 0, H + 20, 30, 70, 40) + box(0, 0, H + 6, 30, 120, 12)
    return drill(body - round_bar(-16, 16, 0, 28), holes("cap")["posts"])


def pin(_):
    return axial(2, 0, up=True) * couplings.pin_bush_gen(LT)


def teeth(x, y, module, n, width, phase=0):
    from build123d import Rot

    v = dict(module_mm=module, teeth=n, face_width_mm=width, bore_diameter_mm=10)
    return axial(x, y) * Rot(0, 0, phase) * gears.spur_gen(v)


def rotor(index):
    y = AXES[index]
    r = JOURNALS[index] / 2
    lo, hi = [(89, 330), (183, 330), (183, 395)][index]
    body = round_bar(lo, hi, y, r)
    # Integral flanges locate the shaft between the two inboard bush faces.
    for a, b in ((197.2, 201), (312, 315.8)):
        body += round_bar(a, b, y, r + 3)
    if index == 0:
        body -= round_bar(213, 237, y, 21) - round_bar(212, 238, y, 16)
        body += teeth(225, y, 2, 20, 24)
        body -= box(130, 0, H + 19, 82, 10, 10)
    elif index == 1:
        body += teeth(225, y, 2, 80, 24, 180 / 80) + teeth(286, y, 2.5, 20, 26)
    else:
        body += teeth(286, y, 2.5, 100, 26, 180 / 100) + teeth(382, y, 4, 20, 24)
        body += round_bar(363, 368, y, 47)
    return body


def sleeve(_):
    from bd_warehouse.gear import SpurGear
    from build123d import Cylinder

    # Broached straight internal teeth to fit both external hubs. Not a crowned catalog coupling.
    cutter = SpurGear(4, 20, 20, 60, root_fillet=1).scale(1.012)
    return axial(397, AXES[2]) * (Cylinder(52, 56) - cutter)


def drum(_):
    y = AXES[2]
    shaft = round_bar(399, 913, y, 24) + teeth(412, y, 4, 20, 24) + round_bar(426, 431, y, 47)
    for a, b in ((467.2, 473), (869, 874.8)):
        shaft += round_bar(a, b, y, 32)
    for a, b in ((490, 500), (840, 850)):
        shaft += round_bar(a, b, y, 246)
    return shaft + (round_bar(490, 850, y, 250) - round_bar(489, 851, y, 244))


def specs(P, M):
    def bush(d, w):
        return (
            round_bar(-w / 2, w / 2, 0, d / 2 + 4)
            - round_bar(-w / 2 - 1, w / 2 + 1, 0, d / 2 + 0.05)
            - box(0, 0, H, w + 2, d + 10, 0.05)
        )

    def frame(x=0, y=0):
        return Frame((x, y, H), PX, UP)

    data = {
        "bed": (
            bed,
            {
                "counter_seat": [frame(190, AXES[1])],
                "output_seat": [frame(190, AXES[2])],
                "pedestals": [frame(x, AXES[2]) for x in POSTS],
            },
        ),
        "motor": (lambda _: mounts.motor(MOTOR), {"shoulder": [frame()]}),
        "pin": (pin, {"motor_bore": [frame(2)], "driven_bore": [frame(89)]}),
        "lid": (lambda _: drill(casing(True), holes("lid")["case"]), {}),
        "cap": (cap, {}),
        "input": (lambda _: rotor(0), {"shaft_end": [frame(89)]}),
        "counter": (lambda _: rotor(1), {"journal": [frame(190, AXES[1])]}),
        "output": (lambda _: rotor(2), {"journal": [frame(190, AXES[2])], "hub": [frame(382, AXES[2])]}),
        "sleeve": (sleeve, {"reducer_mesh": [frame(382, AXES[2])], "drum_mesh": [frame(412, AXES[2])]}),
        "drum": (drum, {"hub": [frame(412, AXES[2])]}),
        "key": (lambda _: box(0, 0, H + 18, 64, 10, 8), {}),
    }
    data["bed"][1]["keys"] = [frame(41), frame(130)]
    for i, (d, w) in enumerate(zip((*JOURNALS, 48), (14, 14, 14, 30))):
        name = f"bush{i}"
        data[name] = (lambda _, d=d, w=w: bush(d, w), {})
        data["bed"][1][name] = (
            [frame(x, AXES[i]) for x in (190, 323)] if i < 3 else [frame(x, AXES[2]) for x in POSTS]
        )
    result = {}
    for name, (gen, axes) in data.items():
        hs = holes(name)
        frames = {k: ("axis", v) for k, v in {"datum": [frame()], **axes}.items()} | hole_frames_of(hs)
        result["conveyor_" + name] = M(
            "Conveyor drive " + name,
            [],
            lambda _, f=frames: f,
            gen,
            lambda _: (None, None, None),
            ", ".join(frames),
            holes=lambda _, h=hs: h,
            hole_names=tuple(hs),
        )
    return result
