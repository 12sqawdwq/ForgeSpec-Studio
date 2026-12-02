"""Handbook spring geometry in its unloaded state.

Table mode selects reviewed d/D calculation rows; custom mode keeps user dimensions and never
borrows a nearby row's properties. Neither mode certifies GB/T 2089 products or fatigue life.
Geometric simplifications: circular wire, ideal pitch transitions, planar round hooks and straight
tangent legs. Extension coils use a 0.01d modelling clearance to avoid tangent self-contact;
the reported theoretical free length remains the handbook's zero-gap value.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

SERIES = "Helical spring series"
CALC = "Helical spring calculation"


def spring_row(v):
    if v.get("dimension_mode", "table") != "table":
        return None
    return next((r for r in library.rows(CALC) if r.get("status") != "unverified"
                 and r["d"] == v.get("wire_diameter_mm") and r["D"] == v.get("mean_diameter_mm")), None)


def dimensions(v):
    d, D, n = (float(v[k]) for k in ("wire_diameter_mm", "mean_diameter_mm", "active_coils"))
    kind = v.get("spring_type", "compression")
    if kind == "compression":
        length = float(v["free_length_mm"])
        pitch = (length - 1.5 * d) / n
        solid = (n + 1.5) * d
    elif kind == "extension":
        pitch, solid = d, (n + 1) * d
        length = solid + 2 * D
    else:
        pitch, solid = d + 0.5, (n + 1) * d
        length = n * pitch + d
    return d, D, n, pitch, length, solid


def conflicts(v):
    out = []
    kind = v.get("spring_type", "compression")
    for name in ("wire_diameter_mm", "mean_diameter_mm", "active_coils"):
        if v.get(name) is None:
            return out
        if not math.isfinite(float(v[name])) or float(v[name]) <= 0:
            out.append((name, "Spring dimensions and active turns must be finite and positive", []))
    if out:
        return out
    d, D, n = (float(v[k]) for k in ("wire_diameter_mm", "mean_diameter_mm", "active_coils"))
    if not 4 <= D / d <= 22:
        out.append(("mean_diameter_mm", "Spring index D/d must be 4..22 (handbook manufacturing tolerance range, tables 12-2-32/35)", []))
    if not 2 <= n <= 110:
        out.append(("active_coils", "Supported modelling range is 2..110 turns (engineering limit)", []))
    if kind in ("compression", "extension") and not n.is_integer():
        out.append(("active_coils", "Ground-end and aligned-hook generators currently support whole active turns only (geometric limitation)", []))
    if v.get("dimension_mode", "table") == "table":
        r = spring_row(v)
        if r is None:
            rows = [r for r in library.rows(CALC) if r.get("status") != "unverified" and r["d"] == d]
            if rows:
                out.append(("mean_diameter_mm", "No verified d/D calculation row; custom dimensions require dimension_mode=custom",
                            [(str(r["D"]), str(r["D"]), False) for r in rows]))
            else:
                out.append(("wire_diameter_mm", "Wire diameter is outside the curated calculation table; choose explicitly or use custom mode",
                            [("1.6 mm", "1.6", False), ("2 mm", "2", False)]))
        for name, series in (("active_coils", kind + "_coils"), ("free_length_mm", "free_length")):
            if (name == "free_length_mm" and kind != "compression") or kind == "torsion":
                continue
            row = library.get(SERIES, series)
            if v.get(name) is not None and v[name] not in row["values"]:
                out.append((name, f"Value is not in handbook table {row['table']}",
                            [(str(x), str(x), False) for x in sorted(row["values"], key=lambda x: abs(x - float(v[name])))[:5]]))
    if kind == "compression" and v.get("free_length_mm") is not None:
        if float(v["free_length_mm"]) <= (n + 1.5) * d:
            out.append(("free_length_mm", "Free length must exceed solid height (n+1.5)d, table 12-2-14, one closed ground turn per end", []))
    if kind == "torsion" and v.get("leg_length_mm") is not None and float(v["leg_length_mm"]) <= 0:
        out.append(("leg_length_mm", "Torsion legs must have positive length", []))
    return out


def looked_up(v):
    r = spring_row(v)
    if not r:
        return []
    rule = f"{CALC}, table 12-2-19, {r['designation']} (geometry reference, not a certified load rating)"
    out = [("table_wire_mm", "Table wire diameter", r["d"], "mm", rule),
           ("table_mean_mm", "Table mean diameter", r["D"], "mm", rule),
           ("mandrel_max_mm", "Maximum mandrel diameter", r["mandrel_max"], "mm", rule),
           ("sleeve_min_mm", "Minimum sleeve diameter", r["sleeve_min"], "mm", rule)]
    if v.get("spring_type", "compression") != "torsion":
        out.append(("reference_rate_per_turn", "Reference single-turn rate", r["rate_per_turn"], "N/mm", rule))
    return out


def frames(v):
    d, D, n, pitch, length, _ = dimensions(v)
    kind = v.get("spring_type", "compression")
    out = {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
           "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
           "top": ("plane", [Frame((0, 0, length), UP, PX)])}
    if kind == "extension":
        out.update({"hook_a": ("axis", [Frame((D / 2, 0, -D / 2 + d / 2), (0, 1, 0), PX)]),
                    "hook_b": ("axis", [Frame((D / 2, 0, n * d * 1.01 + d / 2 + D / 2), (0, 1, 0), PX)])})
    if kind == "torsion":
        angle, leg = 2 * math.pi * n, float(v["leg_length_mm"])
        rise = pitch / math.hypot(math.pi * D, pitch)
        planar = math.sqrt(1 - rise * rise)
        out.update({"leg_a": ("axis", [Frame((D / 2, -leg * planar, d / 2 - leg * rise), (0, planar, rise), PX)]),
                    "leg_b": ("axis", [Frame((D / 2 * math.cos(angle) - leg * planar * math.sin(angle),
                                               D / 2 * math.sin(angle) + leg * planar * math.cos(angle), length - d / 2 + leg * rise),
                                              (-planar * math.sin(angle), planar * math.cos(angle), rise),
                                              (math.cos(angle), math.sin(angle), 0))])})
    return out


def _wire(path, d):
    from build123d import Circle, Plane, sweep

    return sweep(Plane(origin=path @ 0, z_dir=path % 0) * Circle(d / 2), path=path, is_frenet=True)


def generate(v):
    from build123d import Align, Box, Circle, Helix, Line, Plane, ThreePointArc, Transition, Wire, sweep

    d, D, n, pitch, length, _ = dimensions(v)
    kind, R = v.get("spring_type", "compression"), D / 2
    if kind == "compression":
        # Geometric simplification: exact helices with rounded pitch junctions and planar grinding.
        lower = Helix(d, d, R, center=(0, 0, -0.25 * d))
        active = Helix(pitch, n * pitch, R, center=(0, 0, 0.75 * d))
        upper = Helix(d, d, R, center=(0, 0, length - 0.75 * d))
        path = Wire([*lower.edges(), *active.edges(), *upper.edges()])
        body = sweep(Plane(origin=path @ 0, z_dir=path % 0) * Circle(d / 2), path=path, transition=Transition.ROUND)
        return body & Box(D + 3 * d, D + 3 * d, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
    actual_pitch = d * 1.01 if kind == "extension" else pitch
    path = Helix(actual_pitch, n * actual_pitch, R, center=(0, 0, d / 2))
    body = _wire(path, d)
    if kind == "extension":
        # Planar circular hooks; transition necks do not model forming radii or residual stress.
        z0, z1 = d / 2, n * actual_pitch + d / 2
        for z, sign in ((z0, -1), (z1, 1)):
            hook = ThreePointArc((R, 0, z), (R + R, 0, z + sign * R), (R, 0, z + sign * D))
            hook2 = ThreePointArc((R, 0, z + sign * D), (0, 0, z + sign * R), (R - d, 0, z))
            body = body + _wire(hook, d) + _wire(hook2, d)
    else:
        # Geometric simplification: legs follow the helix tangent, including its small axial slope.
        leg = float(v["leg_length_mm"])
        start, end = path @ 0, path @ 1
        joined = Wire([Line(start - (path % 0) * leg, start), *path.edges(), Line(end, end + (path % 1) * leg)])
        body = sweep(Plane(origin=joined @ 0, z_dir=joined % 0) * Circle(d / 2), path=joined)
    return body


def bbox(v):
    d, D, _, _, length, _ = dimensions(v)
    return (D + d, D + d, length) if v.get("spring_type", "compression") == "compression" else (None, None, None)


def part_checks(v):
    d, D, n, pitch, length, solid = dimensions(v)
    kind = v.get("spring_type", "compression")
    out = [("spring_index", 4 <= D / d <= 22, f"D/d = {D/d:g}; handbook tolerance range 4..22")]
    if kind == "compression":
        working = float(v.get("working_length_mm", length))
        out += [("solid_height", working > solid, f"Working length {working:g} > solid height {solid:g} = (n+1.5)d, table 12-2-14"),
                ("free_length", solid < working <= length, f"Solid {solid:g} < working {working:g} <= free {length:g}")]
    else:
        out.append(("free_length", length > 0, f"Theoretical free length {length:g} mm, table " + ("12-2-25; hook inner span; 0.01d coil clearance is a geometric simplification" if kind == "extension" else "12-2-29; gap 0.5 mm")))
    return out


def specs(P, M) -> dict[str, Any]:
    from . import stacked_springs

    return {**stacked_springs.specs(P, M), "helical_spring": M("Helical compression, extension or torsion spring", [
        P("spring_type", "Spring type", None, "str", default="compression", choices=("compression", "extension", "torsion")),
        P("dimension_mode", "Dimensions", None, "str", default="table", choices=("table", "custom")),
        P("wire_diameter_mm", "Wire diameter", required=True, options=lambda v: [("1.6 mm", "1.6", False), ("2 mm", "2", False)]),
        P("mean_diameter_mm", "Mean diameter", required=True, options=lambda v: [(f"{x} mm", str(x), False) for x in (12, 16, 20)]),
        P("active_coils", "Active turns", "turns", required=True, options=lambda v: [(f"{n} turns", str(n), False) for n in (4, 8, 10)]),
        P("free_length_mm", "Free length", required=lambda v: v.get("spring_type", "compression") == "compression",
          options=lambda v: [(f"{h} mm", str(h), False) for h in (30, 40, 50)]),
        P("working_length_mm", "Installed working length"),
        P("leg_length_mm", "Tangent leg length", required=lambda v: v.get("spring_type") == "torsion")],
        frames, generate, bbox,
        "axis for coaxial guide shaft; bottom/top ground seats (compression), hook_a/hook_b axes (extension), leg_a/leg_b axes (torsion). "
        "Unloaded geometry only. Simplifications: ideal pitch transitions, planar hooks, tangent legs; extension coil clearance 0.01d. "
        "User wire/mean diameter/turns are retained; table mode requires exact reviewed rows; custom mode has no table-derived load rating. "
        "No fatigue, buckling, preload or GB/T 2089 product certification.", conflicts=conflicts, looked_up=looked_up)}
