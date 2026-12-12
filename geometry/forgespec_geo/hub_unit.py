"""Third-generation hub bearing unit built from a confirmed dimension table.

The input is a confirmed drawing table (contract/drawing-table.schema.json) and a binding that names
the table row behind each generator role (see tests/fixtures/hub_unit_binding.json). The generator models each dimension at the middle of
its tolerance zone and derives the rest: the ball rows come from the raceway curvature centres, the
outer ring floats to the middle of its axial play. Customer tables stay outside the repository and are
read at run time.

Z runs along the hub axis from the wheel-pilot end of the flange hub (Z = 0) toward the inboard end.
Parts marked `placeholder` in the table have no drawing: they get simplified geometry and are named
and reported as unverified.
"""

from __future__ import annotations

import argparse
import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

BINDING_FORMAT = "forgespec.hub-unit-binding/0"
UNVERIFIED = "未验证"
UNVERIFIED_SUFFIX = "_UNVERIFIED"


class TableError(ValueError):
    pass


class Table:
    """A confirmed drawing table seen through a binding of generator roles to table rows.

    The binding names each role's row as `<drawing>:<feature>:<nominal>[:n]` and is matched on those
    fields; `view`, `label` and `text` are never read. `t(role)` is the middle of the tolerance zone and
    `t.limits(role)` the zone itself; the binding's `modelValues` can set another value inside the zone. Part names, materials and quantities come from the table's parts
    list; a part whose drawing is a `drawing:` gap is a placeholder.
    """

    def __init__(self, table: dict[str, Any], binding: dict[str, Any], overrides: dict[str, float] | None = None):
        if binding.get("format") != BINDING_FORMAT:
            raise TableError(f"expected binding format {BINDING_FORMAT}, got {binding.get('format')!r}")
        self.data, self.binding = table, binding
        self.overrides = overrides or {}
        self.provisional = table.get("status") != "confirmed"
        self.open = {} if not self.provisional else {
            row: c["id"] for c in table.get("clarifications", []) if not c.get("resolution") for row in c["rows"]}
        self.fits: list[tuple[str, str]] = [tuple(f) for f in binding.get("fits", [])]
        self.rows: dict[str, dict[str, Any]] = {role: self._find(spec) for role, spec in binding["roles"].items()}
        # A deliberate modelling value inside the tolerance zone, with its reason, instead of the mid value.
        self.model_values: dict[str, dict[str, Any]] = binding.get("modelValues", {})
        for role, choice in self.model_values.items():
            lo, hi = self.limits(role)
            if not lo - 1e-9 <= choice["value"] <= hi + 1e-9:
                raise TableError(f"{role}: model value {choice['value']} is outside {lo:g}..{hi:g}")
        bom = {b["code"]: b for b in table["bom"]}
        gaps = {g["drawing"] for g in table["gaps"] if g["kind"] == "drawing"}
        self.parts: dict[str, dict[str, Any]] = {}
        for key, p in binding["parts"].items():
            if p["code"] not in bom:
                raise TableError(f"part {key}: {p['code']} is not in the parts list")
            b = bom[p["code"]]
            self.parts[key] = {"name": b["name"], "material": b.get("material"), "color": p["color"], "code": p["code"],
                               "qty": b["quantity"], "placeholder": p["code"] in gaps or bool(p.get("placeholder"))}

    def _find(self, spec: str) -> dict[str, Any]:
        fields = spec.split(":")
        n = int(fields.pop()) if len(fields) == 4 else 1
        drawing, feature, nominal = fields
        hits = sorted((r for r in self.data["rows"] if r["drawing"] == drawing and r["feature"] == feature
                       and r["nominal"] is not None and abs(r["nominal"] - float(nominal)) < 1e-9), key=lambda r: r["id"])
        if len(hits) < n:
            raise TableError(f"no table row {spec}")
        return hits[n - 1]

    @classmethod
    def load(cls, table: str | Path, binding: str | Path, overrides: dict[str, float] | None = None,
             draft: bool = False) -> "Table":
        """Only a confirmed table, unless `draft`: then every result built from it is provisional."""
        from .drawing_table import FORMAT, DrawingTableError, load_confirmed

        if draft:
            data = json.loads(Path(table).read_text(encoding="utf-8"))
            if data.get("format") != FORMAT:
                raise DrawingTableError(f"{table}: not a {FORMAT} table")
        else:
            data = load_confirmed(table)
        return cls(data, json.loads(Path(binding).read_text(encoding="utf-8")), overrides)

    def __call__(self, role: str) -> float:
        if role in self.overrides:
            return float(self.overrides[role])
        if role in self.model_values:
            return float(self.model_values[role]["value"])
        lo, hi = self.limits(role)
        return (lo + hi) / 2

    def limits(self, role: str) -> tuple[float, float]:
        r = self.rows[role]
        tol = r["tolerance"] or {"upper": 0.0, "lower": 0.0}
        return r["nominal"] + tol["lower"], r["nominal"] + tol["upper"]

    def count(self, role: str) -> int:
        return int(round(self(role)))

    def qty(self, role: str) -> int:
        return int(self.rows[role]["quantity"])

    def balls_per_row(self) -> int:
        return self.parts["ball"]["qty"] // 2

    def pitch(self, role: str) -> float:
        from .standards import fmt, thread

        pitch = (self.rows[role].get("thread") or {}).get("pitch")
        if pitch is not None:
            return pitch
        coarse = thread(f"M{fmt(self(role))}")
        if not coarse:
            raise TableError(f"{role}: pitch required for non-catalogue size")
        return coarse["pitch"]

    def assumptions(self) -> dict[str, str]:
        notes = {}
        for role in ("bolt.thread", "outer.hole_thread"):
            source = "bound" if (self.rows[role].get("thread") or {}).get("pitch") is not None else "assumed coarse"
            notes[role] = (f"{source} P={self.pitch(role):g} mm; assumed RH 60° flat roots, 0.04P tap allowance, "
                           "45° bore entries; thread tolerances not checked")
        for role, value in [("bolt.knurl_module", "0.5 mm"), ("bolt.knurl_span", "full knurl length"),
                            ("bolt.tip_d", "d − 1.3P"), ("bolt.tip_angle", "90° included")]:
            if role not in self.rows:
                notes["bolt.thread"] += f"; assumed {role} = {value}"
        notes["bolt.knurl_d"] = "Assumed straight teeth, nearest integer d/module, 0.75 module depth; profile tolerance not checked"
        return notes


def row_geometry(ci: tuple[float, float], co: tuple[float, float], ri: float, ro: float, rb: float):
    """One ball row from the inner and outer raceway curvature centres (r, z) and radii.

    The ball centre lies on the line through both curvature centres, in the middle of the range where the
    ball fits both grooves. Returns the ball centre, the contact angle in degrees and the contact gap
    along that line (negative means the ball overlaps the raceways).
    """
    dr, dz = co[0] - ci[0], co[1] - ci[1]
    d = math.hypot(dr, dz)
    ai, ao = ri - rb, ro - rb
    t = (d - ao + ai) / 2
    centre = (ci[0] + dr / d * t, ci[1] + dz / d * t)
    return centre, math.degrees(math.atan2(abs(dz), abs(dr))), ai + ao - d


def axial_play(rows: list[tuple[tuple[float, float], tuple[float, float], float, float, float]]) -> tuple[float, float]:
    """Axial play of the inner raceways against the outer ones and the shift that centres it.

    Each row is (inner centre, outer centre, inner groove radius, outer groove radius, ball radius). Moving
    the inner raceways by s along Z keeps every ball in both grooves while |dz - s| <= h for each row.
    A negative play is a preload.
    """
    lo, hi = -math.inf, math.inf
    for ci, co, ri, ro, rb in rows:
        a = ri + ro - 2 * rb
        dr, dz = co[0] - ci[0], co[1] - ci[1]
        h = math.sqrt(max(a * a - dr * dr, 0.0))
        lo, hi = max(lo, dz - h), min(hi, dz + h)
    return hi - lo, (hi + lo) / 2


def layout(t: Table) -> dict[str, Any]:
    """Axial stack and ball rows, all derived from the table."""
    z_a = t("flange.pilot_length")
    z_sh = z_a + t("flange.shoulder_height")
    rb = t("ball.diameter") / 2
    ci1 = (t("flange.groove_d") / 2 + t("flange.groove_r"), z_sh - t("flange.groove_axial"))
    ci2 = (t("inner.groove_d") / 2 + t("inner.groove_r"), z_sh + t("inner.groove_axial"))
    ro = t("outer.groove_d") / 2 - t("outer.groove_r")
    spacing = t("outer.groove_spacing")
    # Place the outer ring with its outboard groove centre at X; X sits in the middle of the axial play.
    rows = [(ci1, (ro, 0.0)), (ci2, (ro, spacing))]
    play, shift = axial_play([(ci, co, t("flange.groove_r") if i == 0 else t("inner.groove_r"), t("outer.groove_r"), rb)
                              for i, (ci, co) in enumerate(rows)])
    x = -shift
    co1, co2 = (ro, x), (ro, x + spacing)
    balls = [row_geometry(ci1, co1, t("flange.groove_r"), t("outer.groove_r"), rb),
             row_geometry(ci2, co2, t("inner.groove_r"), t("outer.groove_r"), rb)]
    # The outer ring's raceway position runs from its outboard end face to the outboard raceway centre.
    z_top = co1[1] - t("outer.groove_axial") + t("outer.height")
    return {
        "z_a": z_a, "z_shoulder": z_sh, "outer_top": z_top, "ball_radius": rb,
        "inner_centres": [ci1, ci2], "outer_centres": [co1, co2],
        "rows": [{"centre": c, "contact_angle_deg": a, "contact_gap": g} for c, a, g in balls],
        "axial_play": play,
    }


def revolved(points: list[tuple[float, float]]):
    from build123d import Axis, Polyline, make_face, revolve

    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in points], close=True)), Axis.Z)


def cyl(r: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0):
    from build123d import Cylinder, Pos

    return Pos(x, y, (z0 + z1) / 2) * Cylinder(r, z1 - z0)


def groove(r_centre: float, r_tube: float, z: float):
    from build123d import Pos, Torus

    return Pos(Z=z) * Torus(r_centre, r_tube)


def spline_hole(teeth: int, module: float, pressure_deg: float, d_major: float, d_minor: float, z0: float, z1: float):
    """Internal involute spline hole to GB/T 3478.1: basic space width pi*m/2 on the pitch circle."""
    from build123d import Pos, Spline, ThreePointArc, Wire, extrude, make_face

    alpha = math.radians(pressure_deg)
    rp = module * teeth / 2
    rb = rp * math.cos(alpha)
    inv = lambda a: math.tan(a) - a  # noqa: E731
    psi = math.pi / (2 * teeth)
    r_min, r_maj = d_minor / 2, d_major / 2
    if r_min <= rb:
        raise ValueError("spline minor diameter must lie outside the base circle")

    def half(r: float) -> float:
        return psi + inv(math.acos(rb / r)) - inv(alpha)

    def at(r: float, a: float) -> tuple[float, float]:
        return (r * math.cos(a), r * math.sin(a))

    radii = [r_min + (r_maj - r_min) * i / 8 for i in range(9)]
    pitch = 2 * math.pi / teeth
    edges = []
    for i in range(teeth):
        c = i * pitch
        left = [at(r, c - half(r)) for r in radii]
        right = [at(r, c + half(r)) for r in reversed(radii)]
        edges.append(Spline(*left))
        edges.append(ThreePointArc(left[-1], at(r_maj, c), right[0]))
        edges.append(Spline(*right))
        nxt = c + pitch
        edges.append(ThreePointArc(right[-1], at(r_min, c + pitch / 2), at(r_min, nxt - half(r_min))))
    return Pos(Z=z0) * extrude(make_face(Wire(edges)), amount=z1 - z0)


def flange_hub(t: Table, lay: dict[str, Any]):
    from build123d import Pos, Rot, Box

    z_a, z_sh = lay["z_a"], lay["z_shoulder"]
    h = t("flange.height")
    r_od, r_root = t("flange.od") / 2, t("flange.root_d") / 2
    r_land, r_rel, r_seat = t("flange.land") / 2, t("flange.shoulder_d") / 2, t("flange.seat") / 2
    z_rel = z_sh - t("flange.relief")
    z_seal = z_sh - t("flange.seal_face")
    z_web = z_a + t("flange.web_thickness")
    z_boss = z_a + t("flange.boss_thickness")
    z_step = z_a - t("flange.pilot_step")
    body = revolved([
        (0, 0), (t("flange.pilot_d") / 2, 0), (t("flange.pilot_d") / 2, z_step), (t("flange.pilot_d2") / 2, z_step),
        (t("flange.pilot_d2") / 2, z_a), (r_od, z_a), (r_od, z_web), (r_root, z_web), (r_root, z_seal), (r_land, z_seal),
        (r_land, z_rel), (r_rel, z_rel), (r_rel, z_sh), (r_seat, z_sh), (r_seat, h), (0, h),
    ])
    n, pcd, r_hole = t.qty("flange.bolt_hole"), t("flange.bolt_pcd") / 2, t("flange.bolt_hole") / 2
    # Assumption, labelled: the bolt bosses are 6 mm wider than the hole on each side and run straight
    # to the hub root; the drawing's lobe radii are not modelled. The web between bosses forms the
    # weight-reduction pockets.
    lobe = r_hole + 6
    for i in range(n):
        a = 360 * i / n
        body += Rot(0, 0, a) * (cyl(lobe, z_a, z_boss, pcd) + Pos((pcd + r_root - 1) / 2, 0, (z_a + z_boss) / 2) * Box(pcd - r_root + 1, 2 * lobe, z_boss - z_a))
    for i in range(n):
        a = math.radians(360 * i / n)
        body -= cyl(r_hole, z_a - 1, z_boss + 1, pcd * math.cos(a), pcd * math.sin(a))
    body -= groove(t("flange.groove_d") / 2 + t("flange.groove_r"), t("flange.groove_r"), z_sh - t("flange.groove_axial"))
    z_cb = h - t("flange.counterbore_depth")
    body -= cyl(t("flange.recess_d") / 2, -1, z_a)
    body -= spline_hole(t.count("flange.spline_teeth"), t("flange.spline_module"), t("flange.spline_pressure_angle"),
                        t("flange.spline_major"), t("flange.spline_minor"), z_a - 0.5, z_cb + 0.5)
    body -= cyl(t("flange.counterbore") / 2, z_cb, h + 1)
    return body


def outer_ring(t: Table, lay: dict[str, Any]):
    from build123d import Box, Pos, Rot

    zt = lay["outer_top"]
    zb = zt - t("outer.height")
    zf1 = zt - t("outer.flange_offset")
    zf0 = zf1 - t("outer.flange_thickness")
    (_, zg1), (_, zg2) = lay["outer_centres"]
    r_seal, r_land, r_mid = t("outer.seal_bore") / 2, t("outer.land_d") / 2, t("outer.mid_bore") / 2
    depth = t("outer.seal_depth")
    body = revolved([
        (r_seal, zb), (t("outer.bottom_d") / 2, zb), (t("outer.bottom_d") / 2, zf0), (t("outer.pilot_d") / 2, zf0),
        (t("outer.pilot_d") / 2, zt), (r_seal, zt), (r_seal, zt - depth), (r_land, zt - depth), (r_land, zg2),
        (r_mid, zg2), (r_mid, zg1), (r_land, zg1), (r_land, zb + depth), (r_seal, zb + depth),
    ])
    pcd = t("outer.hole_pcd") / 2
    ear = t("outer.ear_radius")
    plate = cyl(t("outer.flange_outline_d") / 2, zf0, zf1)
    angles = hole_angles(t)
    for a in angles:
        plate += Rot(0, 0, a) * (cyl(ear, zf0, zf1, pcd) + Pos(pcd / 2, 0, (zf0 + zf1) / 2) * Box(pcd, 2 * ear, zf1 - zf0))
    body += plate - cyl(r_seal, zf0 - 1, zf1 + 1)
    from .metric import tap

    cutter = tap(t("outer.hole_thread"), t.pitch("outer.hole_thread"), zf0, zf1)
    body = body.cut(*(Pos(pcd * math.cos(math.radians(a)), pcd * math.sin(math.radians(a))) * cutter for a in angles))
    rc, rt = t("outer.groove_d") / 2 - t("outer.groove_r"), t("outer.groove_r")
    body -= groove(rc, rt, zg1)
    body -= groove(rc, rt, zg2)
    return body


def hole_angles(t: Table) -> list[float]:
    """Outer ring holes: one pair at +/-a about the 0 deg centre line, the other at 180 +/- b."""
    a, b = t("outer.hole_angle_a"), t("outer.hole_angle_b")
    if t.qty("outer.hole_thread") != 4:
        raise ValueError("the outer ring pattern is two symmetric pairs of holes")
    return [a, 180 - b, 180 + b, 360 - a]


def inner_ring(t: Table, lay: dict[str, Any]):
    zs = lay["z_shoulder"]
    w = t("inner.width")
    zg = zs + t("inner.groove_axial")
    # Assumption, labelled: the low land ends as far below the groove centre as the flange relief sits
    # above its own groove (the drawing does not dimension it).
    z_step = zg - (t("flange.groove_axial") - t("flange.relief"))
    body = revolved([
        (t("inner.bore") / 2, zs), (t("inner.land_d") / 2, zs), (t("inner.land_d") / 2, z_step),
        (t("inner.od") / 2, z_step), (t("inner.od") / 2, zs + w), (t("inner.bore") / 2, zs + w),
    ])
    return body - groove(t("inner.groove_d") / 2 + t("inner.groove_r"), t("inner.groove_r"), zg)


def balls(t: Table, lay: dict[str, Any]):
    from build123d import Compound, Pos, Sphere

    n, rb = t.balls_per_row(), lay["ball_radius"]
    return Compound(children=[Pos(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z) * Sphere(rb)
                              for row in lay["rows"] for r, z in [row["centre"]] for i in range(n)])


def cage(t: Table, lay: dict[str, Any], row: int):
    """Placeholder, labelled: a plain ring with spherical pockets. The cage drawing is missing."""
    from build123d import Pos, Sphere

    (r, z), rb, n = lay["rows"][row]["centre"], lay["ball_radius"], t.balls_per_row()
    body = cyl(r + 2, z - 0.7 * rb, z + 0.7 * rb) - cyl(r - 2, z - rb, z + rb)
    for i in range(n):
        a = 2 * math.pi * i / n
        body -= Pos(r * math.cos(a), r * math.sin(a), z) * Sphere(rb + 0.25)
    return body


def seal(r_in: float, r_out: float, z0: float, z1: float):
    """Placeholder, labelled: a solid annulus in the seal pocket."""
    return cyl(r_out, z0, z1) - cyl(r_in, z0 - 1, z1 + 1)


def bolt(t: Table):
    """Local origin at the underside of the head; the tooth band ends at knurl_length."""
    from build123d import Edge, Face, Pos, Wire, extrude
    from .metric import threaded_rod

    r = t("bolt.knurl_d") / 2
    length = t("bolt.knurl_length")
    span = t("bolt.knurl_span") if "bolt.knurl_span" in t.rows else length
    module = t("bolt.knurl_module") if "bolt.knurl_module" in t.rows else 0.5
    if not (0 < span <= length <= t("bolt.neck_length") and 0 < module < r / 2):
        raise TableError("Invalid knurl span, length or module")
    teeth = round(2 * r / module)
    step = math.tau / teeth

    def point(i, radius=r):
        return (radius * math.cos(i * step), radius * math.sin(i * step))

    edges = []
    for i in range(teeth):
        valley = point(i + 0.5, r - 0.75 * module)
        edges.extend([Edge.make_three_point_arc(point(i - 0.12), point(i), point(i + 0.12)),
                      Edge.make_line(point(i + 0.12), valley), Edge.make_line(valley, point(i + 0.88))])
    band = Pos(Z=-length) * extrude(Face(Wire(edges)), amount=span)
    neck = t("bolt.neck_length")
    body = cyl(t("bolt.head_d") / 2, 0, t("bolt.head_thickness"))
    if span < length:
        body += cyl(t("bolt.neck_d") / 2, span - length, 0)
    body += band
    if neck > length:
        body += cyl(t("bolt.neck_d") / 2, -neck, -length)
    tip = t("bolt.tip_d") if "bolt.tip_d" in t.rows else None
    angle = t("bolt.tip_angle") / 2 if "bolt.tip_angle" in t.rows else 45
    return body + threaded_rod(t("bolt.thread"), t.pitch("bolt.thread"), -t("bolt.length"), -neck, tip, angle)


Preview = Callable[[str, list[tuple[str, str, Any]]], None]


def assemble(t: Table, preview: Preview | None = None) -> tuple[dict[str, Any], list[tuple[str, str, Any]]]:
    """Returns the layout and (step name, part key, shape) for every placed body."""
    lay = layout(t)
    zt = lay["outer_top"]
    zb = zt - t("outer.height")
    depth = t("outer.seal_depth")
    r_seal = t("outer.seal_bore") / 2
    nodes = [("flange", "flange", flange_hub(t, lay))]
    if preview:
        preview("flange", nodes)
    nodes += [
        ("inner_ring", "inner", inner_ring(t, lay)),
        ("balls", "ball", balls(t, lay)),
    ]
    if preview:
        preview("rolling", nodes)
    nodes.insert(1, ("outer_ring", "outer", outer_ring(t, lay)))
    nodes += [
        ("cage_outboard", "cage", cage(t, lay, 0)),
        ("cage_inboard", "cage", cage(t, lay, 1)),
        ("seal_outboard", "seal", seal(t("flange.land") / 2 + 0.1, r_seal - 0.1, zb + 0.2, zb + depth - 0.3)),
        ("encoder_seal", "encoder_seal", seal(t("inner.od") / 2 + 0.1, r_seal - 0.1, zt - depth + 0.5, zt - 0.3)),
    ]
    if preview:
        preview("rings", nodes)
    n = t.qty("flange.bolt_hole")
    from build123d import Pos, Rot

    stud = Pos(t("flange.bolt_pcd") / 2, 0, lay["z_a"] + t("flange.boss_thickness")) * bolt(t)
    # STEP product labels belong to the underlying shape, not its location.
    nodes += [(f"bolt_{i + 1}", "bolt", Rot(Z=360 * i / n) * deepcopy(stud)) for i in range(n)]
    return lay, nodes


def hex_color(h: str):
    from build123d import Color

    return Color(int(h[1:3], 16) / 255, int(h[3:5], 16) / 255, int(h[5:7], 16) / 255)


def part_name(info: dict[str, Any]) -> str:
    return f"{info['name']}（{UNVERIFIED}）" if info.get("placeholder") else info["name"]


def step_label(node: str, info: dict[str, Any]) -> str:
    # STEP product names stay ASCII; OCCT writes them as raw bytes (see build.step_name).
    return f"{node}{UNVERIFIED_SUFFIX}" if info.get("placeholder") else node


def build(table: Table, out: str | Path, preview: Preview | None = None) -> dict[str, Any]:
    """Writes model.step and spec.json (Chinese names, materials, colours, placeholders) into out."""
    from build123d import Compound, export_step

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    lay, nodes = assemble(table, preview)
    shapes = []
    for node, key, shape in nodes:
        info = table.parts[key]
        shape.label = step_label(node, info)
        shape.color = hex_color(info["color"])
        shapes.append(shape)
    export_step(Compound(children=shapes, label="hub_unit"), str(out / "model.step"))
    counts: dict[str, int] = {}
    for _, key, _ in nodes:
        counts[key] = counts.get(key, 0) + (2 * table.balls_per_row() if key == "ball" else 1)
    spec = {
        "format": "forgespec.hub-unit-spec/0",
        "title": table.binding.get("title"),
        "provisional": table.provisional,
        "modelChoices": table.model_values,
        "parts": [{"key": k, "name": part_name(i), "material": i["material"], "color": i["color"], "qty": counts.get(k, 0),
                   "drawing": i["code"], "verified": not i["placeholder"],
                   "stepNames": [step_label(n, i) for n, key, _ in nodes if key == k]}
                  for k, i in table.parts.items()],
        "derived": {
            "ballRows": [{"pitchDiameterMm": round(2 * r["centre"][0], 4), "centreZMm": round(r["centre"][1], 4),
                          "contactAngleDeg": round(r["contact_angle_deg"], 3), "contactGapMm": round(r["contact_gap"], 5)}
                         for r in lay["rows"]],
            "axialPlayMm": round(lay["axial_play"], 5),
        },
        "simplifications": [
            *table.assumptions().values(),
            "Flange bolt bosses are straight lobes 6 mm wider than the hole; the drawing's lobe radii are not modelled.",
            "Other chamfers, fillets and the flange seal-land undercut are not modelled.",
        ],
    }
    (out / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return spec


def parse_overrides(items: list[str]) -> dict[str, float]:
    return {k: float(v) for k, v in (i.split("=", 1) for i in items)}


def main(argv: list[str] | None = None) -> int:
    from . import drawing_check

    p = argparse.ArgumentParser(prog="python -m forgespec_geo.hub_unit", description=__doc__.split("\n")[0])
    p.add_argument("table", help="confirmed drawing table (contract/drawing-table.schema.json)")
    p.add_argument("binding", help="hub-unit binding: generator roles to table rows, part colours")
    p.add_argument("--out", required=True, help="output directory for model.step, spec.json and check reports")
    p.add_argument("--set", action="append", default=[], metavar="ROLE=VALUE",
                   help="build with this value instead of the table's (to test that the check catches it)")
    p.add_argument("--no-check", action="store_true", help="skip the drawing-vs-model check")
    p.add_argument("--draft", action="store_true", help="accept an unconfirmed table; every result is provisional")
    a = p.parse_args(argv)
    table = Table.load(a.table, a.binding, draft=a.draft)
    build(Table.load(a.table, a.binding, parse_overrides(a.set), a.draft), a.out)
    if a.no_check:
        return 0
    report = drawing_check.check(table, Path(a.out) / "model.step")
    drawing_check.write(report, a.out)
    print(drawing_check.markdown(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
