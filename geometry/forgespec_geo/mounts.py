"""Installation references, not motor or vibration-isolator selection models."""

from . import library
from .mechanisms import DOWN, PX, UP, Frame

MOTOR = "Y2 B3"
ISOLATOR = "JG rubber isolator"
MOTOR_DIMS = dict(
    shaft_height_mm="H",
    shaft_diameter_mm="D",
    shaft_extension_mm="E",
    transverse_pitch_mm="A",
    axial_pitch_mm="B",
    foot_hole_mm="K",
    shoulder_offset_mm="C",
    keyseat_width_mm="F",
    keyseat_floor_from_underside_mm="G",
)
JG_DIMS = dict(bore_mm="bore", height_mm="H")


def points(r):
    return [
        (x, y) for x in (-r["C"], -r["C"] - r["B"]) for y in (-r["A"] / 2, r["A"] / 2)
    ]


def motor_frames(v):
    r = library.get(MOTOR, v["designation"])
    return {
        "mount": ("plane", [Frame((-r["C"] - r["B"] / 2, 0, 0), DOWN, PX)]),
        "foot_holes": (
            "hole",
            [Frame((x, y, v["foot_thickness_mm"]), UP, PX) for x, y in points(r)],
        ),
        "shaft_shoulder": ("axis", [Frame((0, 0, r["H"]), PX, UP)]),
        "shaft_end": ("axis", [Frame((r["E"], 0, r["H"]), PX, UP)]),
    }


def motor(v):
    from build123d import Box, Cylinder, Pos, Rot

    r = library.get(MOTOR, v["designation"])
    h, t, e = r["H"], v["foot_thickness_mm"], r["E"]
    length = r["L"] - e
    cx = -r["C"] - r["B"] / 2
    # Schematic pedestal and barrel inside the mounting pattern; neither is a casting outline.
    width = r["A"] - 2 * r["K"]
    body = Pos(-length / 2, 0, h) * Rot(0, 90, 0) * Cylinder(width / 2, length)
    body += Pos(cx, 0, h / 2) * Box(r["B"], width / 2, h)
    pad_length = r["B"] + r["AB"] - r["A"]
    body += Pos(cx, 0, t / 2) * Box(pad_length, r["AB"], t)
    for x, y in points(r):
        body -= Pos(x, y, t / 2) * Cylinder(r["K"] / 2, t)
    shaft = Pos(e / 2, 0, h) * Rot(0, 90, 0) * Cylinder(r["D"] / 2, e)
    depth = r["D"] - r["G"]
    shaft -= Pos(e / 2, 0, h + r["D"] / 2 - depth / 2) * Box(e, r["F"], depth)
    return body + shaft


def isolator(v):
    from build123d import Cone, Cylinder, Pos

    r = library.get(ISOLATOR, v["designation"])
    return Pos(0, 0, r["H"] / 2) * (
        Cone(r["d"] / 2, r["D"] / 2, r["H"]) - Cylinder(r["bore"] / 2, r["H"])
    )


def specs(P, M):
    def family(table, dims, params, frames, gen, bbox, note):
        def conflicts(v):
            if not v.get("designation"):
                return []
            r = library.get(table, v["designation"])
            if not r:
                opts = [
                    (x["designation"], x["designation"], False)
                    for x in library.rows(table)
                ]
                return [("designation", "No checked row for this model", opts)]
            out = [
                (
                    name,
                    f"Published nominal: {r[col]} mm",
                    [(str(r[col]), str(r[col]), True)],
                )
                for name, col in dims.items()
                if v.get(name) is not None and v[name] != r[col]
            ]
            if (
                table == MOTOR
                and v.get("foot_thickness_mm") is not None
                and not 0 < v["foot_thickness_mm"] < r["H"]
            ):
                out.append(
                    (
                        "foot_thickness_mm",
                        "Specify a positive foot thickness below the shaft centre",
                        [],
                    )
                )
            if (
                table == ISOLATOR
                and v.get("equal_share_mass_kg") is not None
                and v["equal_share_mass_kg"] <= 0
            ):
                out.append(
                    ("equal_share_mass_kg", "Supported mass must be positive", [])
                )
            return out

        def lookup(v):
            r = library.get(table, v["designation"])
            return [
                (
                    k,
                    k.replace("_", " "),
                    r[c],
                    "mm",
                    f"{table}: {r['designation']}, {c}",
                )
                for k, c in dims.items()
            ]

        return M(
            table,
            [
                P("designation", "Reviewed model", None, "str", required=True),
                *params,
                *(P(k, k.replace("_", " ")) for k in dims),
            ],
            frames,
            gen,
            lambda v: bbox(library.get(table, v["designation"])),
            note,
            conflicts=conflicts,
            looked_up=lookup,
        )

    return {
        "y2_motor_frame": family(
            MOTOR,
            MOTOR_DIMS,
            [P("foot_thickness_mm", "Measured foot thickness", required=True)],
            motor_frames,
            motor,
            lambda r: (r["L"], r["AB"], None),
            "mount at foot pattern centre; foot_holes at pad top; shaft_shoulder/end along +X. Schematic barrel, straight full-length keyseat.",
        ),
        "rubber_isolator": family(
            ISOLATOR,
            JG_DIMS,
            [
                P(
                    "equal_share_mass_kg",
                    "Mass equally shared by copies of this part",
                    "kg",
                )
            ],
            lambda v: {"axis": ("axis", [Frame((0, 0, 0), UP, PX)])},
            isolator,
            lambda r: (r["D"], r["D"], r["H"]),
            "JG envelope with plain axial bore. No flange outline, bonded inserts or threaded ends.",
        ),
    }


def part_checks(family, v, shape, copies):
    if family == "y2_motor_frame":
        r = library.get(MOTOR, v["designation"])
        z = v["foot_thickness_mm"] / 2
        clear = all(
            not shape.is_inside((x, y + r["K"] / 2 - 0.05, z))
            and shape.is_inside((x, y + r["K"] / 2 + 0.05, z))
            for x, y in points(r)
        )
        yield (
            "mount_holes_from_standard",
            "pass" if clear else "fail",
            f"4 x diameter {r['K']} on {r['A']} transverse by {r['B']} axial pitch",
        )
        z = r["H"] - r["D"] / 2
        ok = shape.is_inside((r["E"] - 0.05, 0, z + 0.05)) and not shape.is_inside(
            (r["E"] - 0.05, 0, z - 0.05)
        )
        yield (
            "shaft_end_interface",
            "pass" if ok else "fail",
            f"Centre height {r['H']}; shaft diameter {r['D']} x {r['E']}",
        )
    else:
        r = library.get(ISOLATOR, v["designation"])
        z, rad = r["H"] / 2, r["bore"] / 2
        ok = not shape.is_inside((rad - 0.05, 0, z)) and shape.is_inside(
            (rad + 0.05, 0, z)
        )
        yield (
            "plain_sleeve_bore",
            "pass" if ok else "fail",
            "Plain sleeve; not independent top and bottom threads",
        )
        if v.get("equal_share_mass_kg") and copies:
            force = v["equal_share_mass_kg"] * 9.80665 / copies
            yield (
                "load_per_mount",
                "fail" if force > r["range_max_n"] else "warn",
                f"Equal static share {force:.2f} N/mount ({copies} mounts); group ratings {r['range_min_n']}..{r['range_max_n']} N, individual rating unverified",
            )
