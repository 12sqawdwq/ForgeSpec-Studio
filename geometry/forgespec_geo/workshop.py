"""Machine controls, table slots and centre-drilled shaft ends (mm, +Z axis)."""

from math import sqrt

from . import library
from .mechanisms import DOWN, PX, UP, Frame


SERIES = {
    "handwheel": ("JB/T 7273.3", "diameter_mm"),
    "t_slot_table": ("GB/T 158", "slot_width_mm"),
    "knurled_knob": ("GB/T 6403.3", "module_mm"),
    "shaft_ends": ("GB/T 145", "center_diameter_mm"),
}


def row(kind, v):
    std, key = SERIES[kind]
    return library.get(std, f"{v[key]:g}") if v.get(key) is not None else None


def slots(v):
    n = int(v["slot_count"])
    return [(i - (n - 1) / 2) * v["pitch_mm"] for i in range(n)]


def shaft_length(v):
    return v["left_length_mm"] + v["middle_length_mm"] + v["right_length_mm"]


def tap(size):
    t = library.get("GB/T 196", size)
    return t["d"] - t["pitch"]


def generate(kind, v):
    from build123d import Align, Axis, Box, Compound, Cylinder, Plane, Polygon, Pos, Rectangle, Rot, loft, revolve

    r = row(kind, v)
    base = (Align.CENTER, Align.CENTER, Align.MIN)

    def cyl(d, h):
        return Cylinder(d / 2, h, align=base)

    if kind == "handwheel":
        body = cyl(r["d3"], r["h"])
        rim = Pos(0, 0, r["H"] - r["B"]) * (cyl(r["D"], r["B"]) - cyl(r["D2"], r["B"]))
        for a in (0, 120, 240):
            spoke = loft(
                [
                    Pos(x, 0, z) * (Plane.YZ * Rectangle(r["b1"], r["h3"]))
                    for x, z in [(r["d2"] / 2, r["h"] / 2), (r["D1"] / 2, r["H"] - r["B"] / 2)]
                ]
            )
            body += Rot(0, 0, a) * spoke
        body += rim
        body -= cyl(r["d"], r["H"])
        body -= Box(r["t"] - r["d"] / 2, r["b"], r["h"], align=(Align.MIN, Align.CENTER, Align.MIN))
        mount = Pos(r["D1"] / 2, 0, r["H"] - r["l"])
        journal = library.get("GB/T 196", r["thread"])["d"]
        body -= mount * cyl(journal, r["l"])
        grip = mount * (cyl(journal, r["l"]) + Pos(0, 0, r["l"]) * cyl(r["grip_D"], r["L"]))
        return Compound(children=[body, grip])
    if kind == "knurled_knob":
        return cyl(v["diameter_mm"], v["height_mm"]) - cyl(tap(v["thread"]), v["height_mm"])
    if kind == "t_slot_table":
        l, w, h = (v[k] for k in ("length_mm", "width_mm", "height_mm"))
        body = Box(l, w, h, align=base)
        for y in slots(v):
            body -= Pos(0, y, h - r["Hmin"]) * (
                Box(l, r["Bmin"], r["Cmin"], align=base) + Box(l, r["A"], r["Hmin"], align=base)
            )
        return body

    a, b, c = (v[k] / 2 for k in ("left_diameter_mm", "middle_diameter_mm", "right_diameter_mm"))
    x, y = v["left_length_mm"], v["right_length_mm"]
    length, ch = shaft_length(v), v["chamfer_mm"]
    # The 120-degree protection cone precedes the 60-degree centre seat at each end.
    relief = (r["D2"] - r["D1"]) / (2 * sqrt(3))
    centre = [
        (r["D2"] / 2, 0),
        (r["D1"] / 2, relief),
        (r["d"] / 2, r["l2"]),
        (r["d"] / 2, r["l2"] + r["t"]),
        (0, r["l2"] + r["t"]),
    ]
    profile = [
        (a - ch, 0),
        (a, ch),
        (a, x),
        (b, x),
        (b, length - y),
        (c, length - y),
        (c, length - ch),
        (c - ch, length),
    ]
    profile += [(rad, length - z) for rad, z in centre] + list(reversed(centre))
    return revolve(Plane.XZ * Polygon(*profile, align=None), axis=Axis.Z)


def feature_checks(kind, v, shape):
    r = row(kind, v)
    if kind == "handwheel":
        body, grip = shape.solids()
        floor = r["t"] - r["d"] / 2

        def inside(x, y):
            return body.is_inside((x, y, r["h"] / 2))

        return [
            (
                "keyway_from_standard",
                not inside(floor - 0.02, 0)
                and inside(floor + 0.02, 0)
                and not inside(floor - 0.1, r["b"] / 2 - 0.02)
                and inside(floor - 0.1, r["b"] / 2 + 0.02),
                f"Keyway b={r['b']}, t={r['t']} across bore",
            ),
            (
                "dims_from_standard",
                not inside(0, r["d"] / 2 - 0.02)
                and inside(0, r["d"] / 2 + 0.02)
                and abs(grip.bounding_box().size.Z - r["L"] - r["l"]) < 0.01
                and body.distance_to(grip) < 0.01,
                f"Matched {r['thread']} x {r['L']} grip; bore {r['d']}",
            ),
        ]
    if kind == "knurled_knob":
        radius = tap(v["thread"]) / 2
        inside = lambda x: shape.is_inside((x, 0, v["height_mm"] / 2))
        return [
            (
                "thread_hole_size",
                not inside(radius - 0.01) and inside(radius + 0.01),
                f"{v['thread']} plain tap-drill bore {2 * radius:g} mm; knurl pitch {r['P']} mm (annotation)",
            )
        ]
    if kind == "shaft_ends":
        ok = True
        for end, sign in [(0, 1), (shaft_length(v), -1)]:
            z = end + sign * (r["l2"] + r["t"] / 2)
            ok &= not shape.is_inside((r["d"] / 2 - 0.02, 0, z)) and shape.is_inside((r["d"] / 2 + 0.02, 0, z))
        return [("features_from_standard", ok, f"B {r['d']} pilots at both ends; shoulders unrelieved")]
    h = v["height_mm"]
    bottom = h - r["Hmin"]
    ok = True
    for y in slots(v):
        for width, z in [(r["A"], h - 0.1), (r["Bmin"], bottom + 0.1)]:
            ok &= not shape.is_inside((0, y + width / 2 - 0.01, z)) and shape.is_inside(
                (0, y + width / 2 + 0.01, z)
            )
        side = y + (r["A"] + r["Bmin"]) / 4
        ok &= not shape.is_inside((0, side, bottom + r["Cmin"] - 0.01)) and shape.is_inside(
            (0, side, bottom + r["Cmin"] + 0.01)
        )
    return [
        (
            "features_from_standard",
            ok,
            f"{len(slots(v))} T-slots: neck {r['A']}, undercut {r['Bmin']} x {r['Cmin']}, total depth {r['Hmin']}",
        )
    ]


def specs(P, M):
    def make(kind, fields, description):
        std, key = SERIES[kind]
        params = [
            P(
                k,
                k,
                None if k in ("thread", "slot_count") else "mm",
                "str" if k == "thread" else "num",
                required=True,
            )
            for k in fields.split()
        ]

        standard_fields = {
            "handwheel": {"keyway_width_mm": "b", "across_bore_mm": "t", "grip_length_mm": "L"},
            "knurled_knob": {"knurl_pitch_mm": "P", "knurl_height_mm": "h", "knurl_radius_mm": "r"},
            "shaft_ends": {"centre_mouth_mm": "D2", "centre_seat_mm": "D1"},
            "t_slot_table": {"undercut_width_mm": "Bmin", "undercut_height_mm": "Cmin", "slot_depth_mm": "Hmin"},
        }[kind]
        params.extend(P(k, k) for k in standard_fields)

        def conflicts(v):
            r = row(kind, v)

            def reject(k, choices):
                return [(k, "Select a checked size", [(str(x), str(x), False) for x in choices])]

            if v.get(key) is not None and not r:
                return reject(key, [s["designation"] for s in library.rows(std)])
            if not r:
                return []
            for field, col in standard_fields.items():
                if v.get(field) not in (None, r[col]):
                    return reject(field, [r[col]])
            if kind == "handwheel" and v.get("bore_diameter_mm") not in (None, r["d"]):
                return reject("bore_diameter_mm", [r["d"]])
            if kind == "knurled_knob" and v.get("thread") not in (None, "M6"):
                return reject("thread", ["M6"])
            if kind == "t_slot_table" and v.get("pitch_mm") not in (None, *r["pitches"]):
                return reject("pitch_mm", r["pitches"])
            if any(v.get(p.name) is None for p in params if p.required):
                return []
            if kind == "t_slot_table":
                if v["slot_count"] <= 0 or v["slot_count"] != int(v["slot_count"]):
                    return [("slot_count", "Expected a positive integer count", [])]
                if (
                    v["height_mm"] <= r["Hmin"]
                    or v["width_mm"] <= (v["slot_count"] - 1) * v["pitch_mm"] + r["Bmin"]
                ):
                    return [
                        (
                            "width_mm" if v["height_mm"] > r["Hmin"] else "height_mm",
                            "Leave material around and below the slots",
                            [],
                        )
                    ]
            if kind == "knurled_knob" and v["diameter_mm"] <= 6 + 2 * r["h"]:
                return [("diameter_mm", "Leave material between thread and knurl", [])]
            if kind == "shaft_ends":
                for side in ("left", "right"):
                    if v[side + "_diameter_mm"] <= r["D2"] + 2 * v["chamfer_mm"]:
                        return [(side + "_diameter_mm", "Centre mouth must fit inside the chamfer", [])]
                    if v[side + "_length_mm"] <= max(v["chamfer_mm"], r["l2"] + r["t"]):
                        return [(side + "_length_mm", "Centre hole and chamfer must fit inside end section", [])]
            return []

        def frames(v):
            if any(v.get(p.name) is None for p in params if p.required) or conflicts(v):
                return {}
            r = row(kind, v)
            out = {"bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)])}
            if kind == "t_slot_table":
                out["slots"] = (
                    "plane",
                    [Frame((0, y, v["height_mm"] - r["Hmin"] + r["Cmin"]), DOWN, PX) for y in slots(v)],
                )
            else:
                out["axis"] = ("axis", [Frame((0, 0, 0), UP, PX)])
                if kind == "handwheel":
                    out["grip_axis"] = ("axis", [Frame((r["D1"] / 2, 0, r["H"]), UP, PX)])
                elif kind == "knurled_knob":
                    out["thread"] = ("thread", [Frame((0, 0, v["height_mm"]), UP, PX)])
                else:
                    out["centres"] = ("hole", [Frame((0, 0, 0), DOWN, PX), Frame((0, 0, shaft_length(v)), UP, PX)])
            return out

        def bbox(v):
            r = row(kind, v)
            if kind == "handwheel":
                return r["D"], r["D"], r["H"] + r["L"]
            if kind == "t_slot_table":
                return v["length_mm"], v["width_mm"], v["height_mm"]
            if kind == "knurled_knob":
                return v["diameter_mm"], v["diameter_mm"], v["height_mm"]
            d = max(v[s + "_diameter_mm"] for s in ("left", "middle", "right"))
            return d, d, shaft_length(v)

        def looked_up(v):
            r = row(kind, v)
            return [(k, k, r[col], "mm", f"{std}: {col}") for k, col in standard_fields.items()] if r else []

        return M(
            kind,
            params,
            frames,
            lambda v: generate(kind, v),
            bbox,
            description,
            conflicts=conflicts,
            looked_up=looked_up,
        )

    return {
        k: make(k, fields, desc)
        for k, fields, desc in [
            (
                "handwheel",
                "diameter_mm bore_diameter_mm",
                "Keyed type B wheel and separate cylindrical rotating handle envelope; plain journal.",
            ),
            (
                "t_slot_table",
                "length_mm width_mm height_mm slot_count slot_width_mm pitch_mm",
                "Through T-slots along X. Slot frames at the underside of the lips.",
            ),
            (
                "knurled_knob",
                "diameter_mm height_mm module_mm thread",
                "Finished knurl envelope and plain tap-drill bore. Diamond teeth and thread are not modeled.",
            ),
            (
                "shaft_ends",
                "left_diameter_mm middle_diameter_mm right_diameter_mm left_length_mm middle_length_mm right_length_mm chamfer_mm center_diameter_mm",
                "Stepped shaft with end chamfers and B centres; no shoulder relief or fillets.",
            ),
        ]
    }
