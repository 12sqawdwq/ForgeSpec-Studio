"""Unloaded disc stacks and concentric leaf packs; no fatigue or loaded-shape certification."""

import math

from . import library
from .mechanisms import DOWN, PX, UP, Frame


def disc_row(v):
    return library.get("GB/T 1972", v.get("designation"))


def guide_clearance(d):
    return next(r["clearance"] for r in library.rows("Disc spring guide clearance")
                if r["lower_exclusive"] < d <= r["upper_inclusive"])


def disc_height(v):
    r = disc_row(v)
    return int(v["series_groups"]) * (r["H0"] + (int(v["parallel_count"]) - 1) * r["t"])


def disc_conflicts(v):
    out = []
    r = disc_row(v)
    if v.get("designation") and r is None:
        out.append(("designation", "Only reviewed GB/T 1972 series A category 1/2 rows are available",
                    [(x["designation"], x["designation"], False) for x in library.rows("GB/T 1972")]))
    for key in ("series_groups", "parallel_count"):
        x = float(v.get(key, 1))
        if not math.isfinite(x) or not x.is_integer() or not 1 <= x <= 30:
            out.append((key, "Stack counts must be whole numbers 1..30 (modelling limit)", []))
    if r:
        for key, col in (("outer_diameter_mm", "D"), ("inner_diameter_mm", "d"), ("thickness_mm", "t")):
            if v.get(key) is not None and v[key] != r[col]:
                out.append((key, f"Requested dimension conflicts with {v['designation']}: {r[col]} mm; no substitution", [(str(r[col]), str(r[col]), False)]))
    return out


def disc_looked_up(v):
    r = disc_row(v)
    rule = f"GB/T 1972-2005, handbook table 12-6-2, {r['designation']}"
    return [(name, label, r[col], "mm", rule) for name, label, col in (
        ("table_outer_mm", "Table outside diameter", "D"), ("table_inner_mm", "Table bore", "d"),
        ("table_thickness_mm", "Table thickness", "t"), ("table_free_height_mm", "Single disc free height", "H0"))] + [
        ("reference_load_N", "Single disc reference load", r["P"], "N", rule + "; at published f, not a load rating"),
        ("reference_deflection_mm", "Single disc reference deflection", r["f"], "mm", rule),
        ("guide_clearance_mm", "Recommended guide clearance", guide_clearance(r["d"]), "mm", "Table 12-6-8; diametral interpretation is an engineering assumption")]


def disc_frames(v):
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, disc_height(v)), UP, PX)])}


def disc_generate(v):
    from build123d import Axis, Compound, Plane, Polygon, Pos, revolve

    r = disc_row(v)
    a, b, t, h = r["d"] / 2, r["D"] / 2, r["t"], r["h0"]
    n, groups = int(v["parallel_count"]), int(v["series_groups"])
    discs = []
    group_height = h + n * t
    for group in range(groups):
        for layer in range(n):
            points = [(a, h), (b, 0), (b, t), (a, h + t)]
            if group % 2:
                points = [(x, h + t - z) for x, z in points]
            shape = revolve(Plane.XZ * Polygon(*points, align=None), axis=Axis.Z)
            discs.append(Pos(0, 0, group * group_height + layer * t) * shape)
    # Keep contacting discs as separate solids; sharp edges and axial thickness are idealizations.
    return Compound(children=discs)


def disc_checks(v):
    r = disc_row(v)
    i, n = int(v["series_groups"]), int(v["parallel_count"])
    height = disc_height(v)
    working = float(v.get("working_height_mm", height))
    return [("stack_arrangement", i > 0 and n > 0,
             f"{i} alternating groups x {n} nested discs = {i*n}; H={height:g}, reference load={n*r['P']:g} N, deflection={i*r['f']:g} mm (table 12-6-6, friction ignored)"),
            ("solid_height", i * n * r["t"] < working <= height,
             f"Solid {i*n*r['t']:g} < working {working:g} <= free {height:g} mm; geometry remains unloaded")]


def leaf_conflicts(v):
    out = []
    names = ("length_mm", "width_mm", "thickness_mm", "camber_mm", "eye_bore_mm", "leaf_step_mm", "bolt_diameter_mm", "leaf_count")
    for key in names:
        if v.get(key) is not None and (not math.isfinite(float(v[key])) or float(v[key]) <= 0):
            out.append((key, "Leaf dimensions must be finite and positive", []))
    if out or any(v.get(k) is None for k in names):
        return out
    L, w, t, h, count = (float(v[k]) for k in ("length_mm", "width_mm", "thickness_mm", "camber_mm", "leaf_count"))
    if not count.is_integer() or not 1 <= count <= 20:
        out.append(("leaf_count", "Whole leaf count 1..20 required (modelling limit)", []))
    if h >= L / 2:
        out.append(("camber_mm", "Camber must be less than half the eye-to-eye chord", []))
    if L - (count - 1) * v["leaf_step_mm"] <= 2 * v["bolt_diameter_mm"]:
        out.append(("leaf_step_mm", "Shortest leaf must extend beyond the centre bolt", []))
    if v["bolt_diameter_mm"] + 1 >= w:
        out.append(("bolt_diameter_mm", "Centre hole (bolt + 1 mm engineering clearance) must fit the leaf width", []))
    if v.get("dimension_mode", "table") == "table":
        row = library.get("Leaf spring sections", f"{w:g}")
        if row is None:
            out.append(("width_mm", "Width is outside table 12-11-1; use explicit custom mode for other sections",
                        [(str(r["width"]), str(r["width"]), False) for r in library.rows("Leaf spring sections")]))
        elif t not in row["thicknesses"]:
            out.append(("thickness_mm", "Thickness is not listed for this width in table 12-11-1",
                        [(str(x), str(x), False) for x in row["thicknesses"]]))
    return out


def leaf_looked_up(v):
    if v.get("dimension_mode", "table") == "custom":
        return []
    return [("table_width_mm", "Table section width", v["width_mm"], "mm", "Handbook table 12-11-1"),
            ("table_thickness_mm", "Table section thickness", v["thickness_mm"], "mm", "Handbook table 12-11-1; does not prescribe length or camber")]


def leaf_frames(v):
    L, h, t, eye = (float(v[k]) for k in ("length_mm", "camber_mm", "thickness_mm", "eye_bore_mm"))
    return {"centre": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "seat": ("plane", [Frame((0, 0, -(int(v["leaf_count"]) - 0.5) * t), DOWN, PX)]),
            "eye_a": ("axis", [Frame((-L / 2, 0, h + (eye + t) / 2), (0, 1, 0), PX)]),
            "eye_b": ("axis", [Frame((L / 2, 0, h + (eye + t) / 2), (0, 1, 0), PX)])}


def leaf_generate(v):
    from build123d import Align, Compound, Cylinder, Plane, Pos, Rectangle, Rot, ThreePointArc, sweep

    L, w, t, h, eye, step, bolt = (float(v[k]) for k in ("length_mm", "width_mm", "thickness_mm", "camber_mm", "eye_bore_mm", "leaf_step_mm", "bolt_diameter_mm"))
    count = int(v["leaf_count"])
    radius = (L * L / 4 + h * h) / (2 * h)
    hole = Pos(0, 0, -count * t) * Cylinder((bolt + 1) / 2, count * t + h + t, align=(Align.CENTER, Align.CENTER, Align.MIN))
    leaves = []
    for i in range(count):
        r, half = radius + i * t, (L - i * step) / 2
        z = radius - math.sqrt(r * r - half * half)
        path = ThreePointArc((-half, 0, z), (0, 0, -i * t), (half, 0, z))
        shape = sweep(Plane(origin=path @ 0, x_dir=(0, 1, 0), z_dir=path % 0) * Rectangle(w, t), path=path)
        if i == 0:
            # Geometric simplification: closed circular eyes intersect the main leaf; no formed roll transition.
            ring = Cylinder(eye / 2 + t, w) - Cylinder(eye / 2, w + 2)
            for x in (-L / 2, L / 2):
                shape = shape + Pos(x, 0, h + (eye + t) / 2) * Rot(90, 0, 0) * ring
        leaves.append(shape - hole)
    # Simplified unthreaded centre bolt and integral round head; no fastener standard is claimed.
    shank = Pos(0, 0, -(count - 0.5) * t) * Cylinder(bolt / 2, count * t + t, align=(Align.CENTER, Align.CENTER, Align.MIN))
    head = Pos(0, 0, 1.5 * t) * Cylinder(bolt, t / 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Compound(children=[*leaves, shank + head])


def leaf_checks(v):
    ratio = float(v["width_mm"]) / float(v["thickness_mm"])
    return [("section_ratio", 6 < ratio < 12, f"b/h={ratio:g}; handbook recommended 6<b/h<12, not a load certification")]


def specs(P, M):
    return {
        "disc_spring": M("GB/T 1972 A-series disc spring or stack", [
            P("designation", "Disc designation", None, "str", required=True,
              options=lambda v: [(r["designation"], r["designation"], False) for r in library.rows("GB/T 1972")]),
            P("series_groups", "Alternating groups", "groups", default=1),
            P("parallel_count", "Nested discs per group", "discs", default=1),
            P("outer_diameter_mm", "Requested outside diameter"), P("inner_diameter_mm", "Requested bore"),
            P("thickness_mm", "Requested thickness"), P("working_height_mm", "Installed height")],
            disc_frames, disc_generate, lambda v: (disc_row(v)["D"], disc_row(v)["D"], disc_height(v)),
            "axis for inner guide shaft; bottom/top seats. Series groups alternate, discs in each group nest. "
            "A category 1/2 only. Sharp conical unloaded geometry; no bearing flats, friction, stress or fatigue certification. "
            "Guide clearance is assumed diametral; confirm the manufacturing fit.", conflicts=disc_conflicts, looked_up=disc_looked_up),
        "leaf_spring": M("Custom concentric leaf spring pack with eyes and centre bolt", [
            P("dimension_mode", "Section dimensions", None, "str", default="table", choices=("table", "custom")),
            *[P(k, label, required=True) for k, label in (("length_mm", "Eye-to-eye chord"), ("width_mm", "Leaf width"),
                ("thickness_mm", "Leaf thickness"), ("camber_mm", "Main leaf centreline camber"), ("eye_bore_mm", "Eye bore"),
                ("leaf_step_mm", "Chord reduction per leaf"), ("bolt_diameter_mm", "Centre bolt diameter"))],
            P("leaf_count", "Leaf count", "leaves", required=True)],
            leaf_frames, leaf_generate, lambda v: (None, v["width_mm"], None),
            "eye_a/eye_b transverse pin axes; centre bolt axis and bottom seat. Only width/thickness are table-derived. "
            "User supplies chord, camber, eye bore, count, chord reduction and bolt diameter. Concentric circular leaves, "
            "closed circular eyes and unthreaded centre bolt are geometric simplifications; 1 mm bolt-hole clearance is an engineering assumption. "
            "No prestress, graduated stiffness, contact friction, fatigue or vehicle-load certification.", conflicts=leaf_conflicts, looked_up=leaf_looked_up),
    }
