"""Reference geometry, not a load rating or a manufacturing drawing."""

import math

from . import library
from .mechanisms import Frame, PX, UP


TABLES = {
    "crane_hook": "Single hook 1.6",
    "pulley_block": "Cast sheave 12",
    "rope_drum": "Drum series 14",
    "trough_idler": "Trough idler G404",
}
KEYS = {
    "crane_hook": "designation",
    "pulley_block": "diameter_mm",
    "rope_drum": "diameter_mm",
    "trough_idler": "designation",
}


def row(family, v):
    value = v.get(KEYS[family])
    key = f"{value:g}" if isinstance(value, (float, int)) else value
    return library.get(TABLES[family], key)


def conflicts(family, v):
    r = row(family, v)
    if not r:
        if v.get(KEYS[family]) is None:
            return []
        opts = [s["designation"] for s in library.rows(TABLES[family])]
        return [(KEYS[family], "Choose a reviewed table row", [(s, s, i == 0) for i, s in enumerate(opts)])]
    if "rope_le" in r and v.get("rope_mm") is not None and not r["rope_gt"] < v["rope_mm"] <= r["rope_le"]:
        return [
            (
                "rope_mm",
                f"Reviewed interval: ({r['rope_gt']}, {r['rope_le']}] mm",
                [(str(r["rope_le"]), str(r["rope_le"]), True)],
            )
        ]
    checks = {
        "crane_hook": [("capacity_t", "capacity_t"), ("thread", "thread")],
        "trough_idler": [("belt_width_mm", "B"), ("diameter_mm", "D")],
    }.get(family, [])
    for key, column in checks:
        if v.get(key) is not None and v[key] != r[column]:
            choice = str(r[column])
            return [(key, "User value differs from selected row", [(choice, choice, True)])]
    if family == "rope_drum":
        if v.get("length_mm") and v["length_mm"] <= 2 * r["P1"]:
            return [("length_mm", "Leave one plain runout pitch at each end", [])]
        if v.get("flange_diameter_mm") and v["flange_diameter_mm"] <= r["D"] + 2 * r["H1_min"]:
            return [("flange_diameter_mm", "Flanges must clear groove crests", [])]
    if family == "pulley_block" and v.get("bore_mm") and v["bore_mm"] >= r["D"]:
        return [("bore_mm", "Bore must fit inside groove bottom", [])]
    if family == "pulley_block" and v.get("crossbeam_mm") and v.get("bore_mm") and v["bore_mm"] >= v["crossbeam_mm"]:
        return [("bore_mm", "Axle bore must leave material on both sides of the plate", [])]
    if family == "crane_hook" and v.get("stock_mm") and v.get("bend_radius_mm"):
        stock, bend = v["stock_mm"] / 2, v["bend_radius_mm"]
        if bend <= stock or bend + stock >= r["l4"] - r["l2"]:
            return [("bend_radius_mm", "Bend must clear the shoulder and have a positive inside radius", [])]
    return []


def drum(v):
    from build123d import Circle, Compound, Cylinder, Helix, Plane, Pos, sweep

    r = row("rope_drum", v)
    root, depth, pitch, radius = r["D"] / 2, r["H1_min"], r["P1"], r["r"]
    length, t = v["length_mm"], v["flange_thickness_mm"]
    body = Pos(0, 0, length / 2) * Cylinder(root + depth, length)
    path = Helix(pitch, length - 2 * pitch, root + radius, center=(0, 0, pitch))
    tool = sweep(Plane(origin=path @ 0, z_dir=path % 0) * Circle(radius), path=path, is_frenet=True)
    body -= tool
    flange = Cylinder(v["flange_diameter_mm"] / 2, t)
    return Compound(children=[body, Pos(0, 0, -t / 2) * flange, Pos(0, 0, length + t / 2) * flange])


def pulley(v):
    from build123d import Axis, Box, Compound, Cylinder, Face, Pos, Wire, Edge, revolve

    r = row("pulley_block", v)
    root, rr, h, w, b = r["D"] / 2, r["r"], r["H"], r["W"] / 2, r["B_cast"] / 2
    bore = v["bore_mm"] / 2
    # Simplification: semicircular groove root and straight sides; no rim fillets, spokes or bearings.
    points = [(bore, 0, -b), (root + h, 0, -b), (root + h, 0, -w), (root + rr, 0, -rr)]
    edges = [Edge.make_line(p, q) for p, q in zip(points, points[1:])]
    edges += [Edge.make_three_point_arc(points[-1], (root, 0, 0), (root + rr, 0, rr))]
    points = [(root + rr, 0, rr), (root + h, 0, w), (root + h, 0, b), (bore, 0, b), (bore, 0, -b)]
    edges += [Edge.make_line(p, q) for p, q in zip(points, points[1:])]
    wheel = revolve(Face(Wire(edges)), axis=Axis.Z)
    t, gap, beam = v["plate_mm"], v["side_gap_mm"], v["crossbeam_mm"]
    x = root + h + gap + beam / 2
    plate = Pos(x / 2, 0, 0) * Box(x + beam, beam, t) - Cylinder(bore, t * 2)
    return Compound(
        children=[
            wheel,
            *[Pos(0, 0, sign * (b + gap + t / 2)) * plate for sign in (-1, 1)],
            Pos(x, 0, 0) * Box(beam, beam, 2 * (b + gap)),
        ]
    )


def hook(v):
    from build123d import Cylinder, Pos, Plane, Circle, Edge, Wire, sweep

    r = row("crane_hook", v)
    # Simplification: circular stock and a semicircular saddle; stock and bend radius are design inputs, not forged dimensions.
    stock, bend = v["stock_mm"] / 2, v["bend_radius_mm"]
    if bend <= stock or bend + stock >= r["l4"] - r["l2"]:
        raise ValueError("Hook bend must clear the shank shoulder and leave a positive inner radius")
    z = -r["l4"] + bend - stock
    edges = [
        Edge.make_line((0, 0, -r["l2"]), (0, 0, z)),
        Edge.make_three_point_arc((0, 0, z), (bend, 0, z - bend), (2 * bend, 0, z)),
    ]
    path = Wire(edges)
    body = sweep(Plane(origin=path @ 0, z_dir=path % 0) * Circle(stock), path=path)
    for start, end, d in (
        (0, r["m"], int(r["thread"][1:])),
        (r["m"], r["m"] + r["n"], r["d4"]),
        (r["m"] + r["n"], r["l2"], r["d2"]),
    ):
        body += Pos(0, 0, -(start + end) / 2) * Cylinder(d / 2, end - start)
    return body


def roller_poses(v, r):
    angle = math.radians(r["angle_deg"])
    half, d = r["L"] / 2, r["D"] / 2
    x = r["C"] / 2 + d * math.sin(angle) - half * math.cos(angle)
    z = r["H2"] - d * math.cos(angle) - half * math.sin(angle)
    return [(0, r["H1"] + v["base_face_offset_mm"], 90), (x, z, 90 - r["angle_deg"]), (-x, z, -90 + r["angle_deg"])]


def idler(v):
    from build123d import Box, Compound, Cylinder, Pos, Rot

    r = row("trough_idler", v)
    half = r["L"] / 2
    roller = Cylinder(r["D"] / 2, r["L"])
    ext = r["n"] + r["m"]
    roller += Cylinder(r["d1"] / 2, r["L"] + 2 * ext)
    for end in (-1, 1):
        for sign in (-1, 1):
            roller -= Pos(0, sign * (r["b"] + r["d1"]) / 2, end * (half + ext - r["n"] / 2)) * Box(
                2 * r["d1"], r["d1"], r["n"]
            )
    return Compound(children=[Pos(x, 0, z) * Rot(0, tilt, 0) * roller for x, z, tilt in roller_poses(v, r)])


def part_checks(family, v, shape):
    r = row(family, v)
    if family == "pulley_block":
        wheel = shape.children[0]
        root = r["D"] / 2
        good = (
            wheel.is_inside((root - 0.1, 0, 0))
            and not wheel.is_inside((root + 0.1, 0, 0))
            and r["r"] >= v["rope_mm"] / 2
        )
        yield (
            "groove_matches_rope",
            good,
            f"Groove bottom diameter {2 * root:g} mm, radius {r['r']:g} mm; rope {v['rope_mm']:g} mm",
        )
    if family == "rope_drum":
        barrel = shape.children[0]
        pitch, root = r["P1"], r["D"] / 2
        # Opposite meridians meet a single-start groove half a pitch apart.
        z = v["length_mm"] / 2
        phase = 2 * math.pi * (z - pitch) / pitch
        probe = (root + r["H1_min"] / 2) * math.cos(phase), (root + r["H1_min"] / 2) * math.sin(phase)
        good = not barrel.is_inside((*probe, z)) and barrel.is_inside((-probe[0], -probe[1], z))
        yield "groove_pitch_from_standard", good, f"Single-start pitch {pitch:g} mm, root diameter {2 * root:g} mm"
    if family == "crane_hook":
        z = -r["m"] / 2
        radius = int(r["thread"][1:]) / 2
        good = shape.is_inside((radius - 0.1, 0, z)) and not shape.is_inside((radius + 0.1, 0, z))
        yield (
            "dims_from_standard",
            good,
            f"{r['designation']}: {r['thread']} nominal envelope, {r['capacity_t']} t table entry; not verification of load capacity",
        )
    if family == "trough_idler":
        mid, left, right = shape.children
        size = mid.bounding_box().size
        good = (
            abs(size.X - r["L"] - 2 * (r["n"] + r["m"])) < 1e-4
            and abs(size.Z - r["D"]) < 1e-4
            and all(abs(s.bounding_box().max.Z - r["H2"]) < 1e-4 for s in (left, right))
        )
        yield (
            "dims_from_standard",
            good,
            f"Three rollers: body {r['L']} × Ø{r['D']} mm; outer upper corners at H2={r['H2']} mm",
        )


def specs(P, M):
    def params(*names):
        return [P(k, k.replace("_", " "), required=True) for k in names]

    def make(family, gen, fields, frames, desc):
        def bbox(v):
            r = row(family, v)
            if family == "pulley_block":
                return None, None, r["B_cast"] + 2 * (v["side_gap_mm"] + v["plate_mm"])
            if family == "crane_hook":
                return None, None, r["l4"] + v["stock_mm"]
            if family == "rope_drum":
                return v["flange_diameter_mm"], v["flange_diameter_mm"], v["length_mm"] + 2 * v["flange_thickness_mm"]
            return None, r["D"], None

        return M(
            family,
            fields,
            frames,
            gen,
            bbox,
            desc,
            conflicts=lambda v: conflicts(family, v),
        )

    def axis(x=0, y=0, z=0):
        return ("axis", [Frame((x, y, z), UP, PX)])

    return {
        "crane_hook": make(
            "crane_hook",
            hook,
            [
                P("designation", "Hook number, strength and duty", None, "str", required=True),
                P("thread", "Shank thread", None, "str"),
                P("capacity_t", "Capacity", "t"),
                *params("stock_mm", "bend_radius_mm"),
            ],
            lambda v: {"shank": axis()},
            "Type I nominal shank. Plain thread envelope; user-sized semicircular bow, no forged contour or load verification.",
        ),
        "pulley_block": make(
            "pulley_block",
            pulley,
            params("diameter_mm", "rope_mm", "plate_mm", "side_gap_mm", "crossbeam_mm", "bore_mm"),
            lambda v: {
                "axle": axis(),
                "crossbeam": axis(
                    v["diameter_mm"] / 2 + row("pulley_block", v)["H"] + v["side_gap_mm"] + v["crossbeam_mm"] / 2
                ),
            },
            "One cast sheave, two bored side plates and square crossbeam; user-specified block structure, no rope or bearings.",
        ),
        "rope_drum": make(
            "rope_drum",
            drum,
            params("diameter_mm", "rope_mm", "length_mm", "flange_diameter_mm", "flange_thickness_mm"),
            lambda v: {"shaft_axis": axis()},
            "Solid barrel and two flanges; circular helical cutter, one pitch of plain runout at each end, no crest blend or shaft bore.",
        ),
        "trough_idler": make(
            "trough_idler",
            idler,
            [
                P("designation", "Roller code", None, "str", required=True),
                P("belt_width_mm", "Belt width"),
                P("diameter_mm", "Roller diameter"),
                *params("base_face_offset_mm"),
            ],
            lambda v: {
                "roller_axes": (
                    "axis",
                    [
                        Frame((x, 0, z), (math.sin(math.radians(a)), 0, math.cos(math.radians(a))), (0, 1, 0))
                        for x, z, a in roller_poses(v, row("trough_idler", v))
                    ],
                )
            },
            "Three roller envelopes with shaft flats; no frame or internal bearings. Supply the offset between the H1 and H2 base faces.",
        ),
    }
