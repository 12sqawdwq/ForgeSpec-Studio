"""Drawing-vs-model check for the hub unit: measure the exported STEP and compare with the table.

Every model value comes from the STEP file read back with OCP: cylinder, torus, sphere and plane
faces, point classification and boolean intersections. Probe positions use the drawing values, never
the generator's layout, so an export or assembly error shows up as a deviation or a missing feature.
Rows of placeholder parts and rows with no measurement are reported as not checked, never as passed.
"""

from __future__ import annotations

import json
import math
from itertools import combinations
from pathlib import Path
from typing import Any, Callable

from .hub_unit import UNVERIFIED_SUFFIX, Table, axial_play, row_geometry

EPS = 1e-6


def _faces(shape):
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        yield TopoDS.Face(ex.Current())
        ex.Next()


class Part:
    """Analytic faces of one STEP body, in assembly coordinates."""

    def __init__(self, name: str, shape):
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
        from OCP.TopAbs import TopAbs_REVERSED

        self.name, self.shape = name, shape
        self.cylinders: list[tuple[float, float, float]] = []  # (radius, axis x, axis y) for axes along Z
        self.tori: list[tuple[float, float, float]] = []  # (major, minor, centre z) for axes along Z
        self.spheres: list[tuple[float, float, float, float]] = []  # (radius, x, y, z)
        self.planes: list[tuple[float, int, Any]] = []  # (z, outward normal sign, face) for faces normal to Z
        for f in _faces(shape):
            s = BRepAdaptor_Surface(f)
            kind = s.GetType()
            if kind == GeomAbs_Cylinder:
                c = s.Cylinder()
                d, p = c.Axis().Direction(), c.Axis().Location()
                if abs(abs(d.Z()) - 1) < 1e-9:
                    self.cylinders.append((c.Radius(), p.X(), p.Y()))
            elif kind == GeomAbs_Torus:
                t = s.Torus()
                d, p = t.Axis().Direction(), t.Location()
                if abs(abs(d.Z()) - 1) < 1e-9 and math.hypot(p.X(), p.Y()) < 1e-6:
                    self.tori.append((t.MajorRadius(), t.MinorRadius(), p.Z()))
            elif kind == GeomAbs_Sphere:
                sp = s.Sphere()
                p = sp.Location()
                self.spheres.append((sp.Radius(), p.X(), p.Y(), p.Z()))
            elif kind == GeomAbs_Plane:
                pl = s.Plane()
                n = pl.Axis().Direction().Z()
                if abs(abs(n) - 1) < 1e-9:
                    sign = 1 if n > 0 else -1
                    if f.Orientation() == TopAbs_REVERSED:
                        sign = -sign
                    self.planes.append((pl.Location().Z(), sign, f))
        self.tori = sorted(set((round(a, 9), round(b, 9), round(c, 9)) for a, b, c in self.tori), key=lambda x: x[2])

    def z_range(self) -> tuple[float, float]:
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib

        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(self.shape, box, False, False)
        return box.CornerMin().Z(), box.CornerMax().Z()

    def coaxial(self, nominal_d: float, x: float = 0.0, y: float = 0.0) -> float:
        """Diameter of the cylinder about (x, y) closest to the drawing value."""
        ds = sorted({round(2 * r, 9) for r, cx, cy in self.cylinders if math.hypot(cx - x, cy - y) < 1e-6})
        return _closest(ds, nominal_d, f"{self.name}: cylinder near Ø{nominal_d:g}")

    def holes(self, nominal_d: float) -> list[tuple[float, float, float]]:
        """Off-axis bores near the drawing diameter: (diameter, x, y), one per axis."""
        found = {}
        for r, x, y in self.cylinders:
            if math.hypot(x, y) > 1 and abs(2 * r - nominal_d) <= max(1.0, 0.05 * nominal_d):
                found.setdefault((round(x, 6), round(y, 6)), 2 * r)
        return [(d, x, y) for (x, y), d in found.items()]

    def plane_at(self, x: float, y: float, sign: int) -> float:
        """Z of the face normal to Z, facing `sign`, that contains (x, y)."""
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCP.BRepExtrema import BRepExtrema_DistShapeShape
        from OCP.gp import gp_Pnt

        hits = []
        for z, s, f in self.planes:
            if s != sign:
                continue
            v = BRepBuilderAPI_MakeVertex(gp_Pnt(x, y, z)).Vertex()
            d = BRepExtrema_DistShapeShape(v, f)
            if d.IsDone() and d.Value() < 1e-6:
                hits.append(z)
        if len(set(round(z, 9) for z in hits)) != 1:
            raise Missing(f"{self.name}: {'+' if sign > 0 else '-'}Z face at ({x:.2f}, {y:.2f}) found {len(hits)} times")
        return hits[0]

    def pitch(self, x, y, radius, bottom, top, expected):
        """Intersect the flanks along two axial lines a quarter turn apart."""
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

        probe = IntCurvesFace_ShapeIntersector()
        probe.Load(self.shape, 1e-7)
        sections = []
        for angle in (0.31, 0.31 + math.pi / 2):
            origin = gp_Pnt(x + radius * math.cos(angle), y + radius * math.sin(angle), 0)
            probe.Perform(gp_Lin(origin, gp_Dir(0, 0, 1)), bottom, top)
            sections.append(sorted(probe.WParameter(i + 1) for i in range(probe.NbPnt())))
        a, b = sections
        steps = [v - u for line in sections for u, v in zip(line, line[2:])]
        if min(len(a), len(b)) < 3 or any(min(abs(z + expected / 4 - w) for w in b) > 0.002 for z in a[:-1]):
            raise Missing(f"{self.name}: expected helical flank crossings at P={expected:g}")
        return max(steps, key=lambda v: abs(v - expected))

    def inside(self, x: float, y: float, z: float) -> bool:
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.TopAbs import TopAbs_IN
        from OCP.gp import gp_Pnt

        if not hasattr(self, "_classifier"):
            self._classifier = BRepClass3d_SolidClassifier(self.shape)
        self._classifier.Perform(gp_Pnt(x, y, z), 1e-9)
        return self._classifier.State() == TopAbs_IN


class Missing(Exception):
    """A feature the drawing calls for is not in the STEP model."""


def _closest(values: list[float], nominal: float, what: str) -> float:
    window = max(1.0, 0.05 * abs(nominal))
    near = [v for v in values if abs(v - nominal) <= window]
    if not near:
        raise Missing(f"{what}: none within ±{window:g}")
    return min(near, key=lambda v: abs(v - nominal))


def load(step: str | Path) -> dict[str, Part]:
    """STEP bodies by product name, read with OCP's STEP CAF reader (via build123d's import_step)."""
    from build123d import import_step

    parts = {}
    for c in import_step(str(step)).children:
        name = c.label.removesuffix(UNVERIFIED_SUFFIX)
        parts[name] = Part(name, c.wrapped)
    return parts


def _angles(holes: list[tuple[float, float, float]]) -> list[float]:
    return sorted(math.degrees(math.atan2(y, x)) % 360 for _, x, y in holes)


def _gaps(angles: list[float]) -> list[float]:
    return [(angles[(i + 1) % len(angles)] - a) % 360 for i, a in enumerate(angles)]


def _bisect(f: Callable[[float], bool], a: float, b: float, n: int = 50) -> float:
    """Boundary between a (f false) and b (f true)."""
    for _ in range(n):
        m = (a + b) / 2
        if f(m):
            b = m
        else:
            a = m
    return (a + b) / 2


def measure_flange(t: Table, p: Part, m: dict[str, Any]) -> None:
    z0, z1 = p.z_range()
    m["flange.height"] = z1 - z0
    holes = p.holes(t("flange.bolt_hole"))
    if not holes:
        raise Missing("flange: no bolt holes")
    angles = _angles(holes)
    m["count:flange.bolt_hole"] = len(holes)
    m["flange.bolt_hole"] = max((d for d, _, _ in holes), key=lambda d: abs(d - t("flange.bolt_hole")))
    radii = [math.hypot(x, y) for _, x, y in holes]
    m["flange.bolt_pcd"] = 2 * max(radii, key=lambda r: abs(2 * r - t("flange.bolt_pcd")))
    m["_flange.bolt_spacing"] = max(abs(g - 360 / len(holes)) for g in _gaps(angles))
    m["_flange.holes"] = holes
    a0 = math.radians(angles[0])
    mid = a0 + math.pi / len(holes)
    od, pcd = t("flange.od") / 2, t("flange.bolt_pcd") / 2
    polar = lambda r, a: (r * math.cos(a), r * math.sin(a))  # noqa: E731
    z_a = p.plane_at(*polar((od + pcd) / 2, mid), -1)
    m["_flange.z_a"] = z_a
    m["flange.pilot_length"] = z_a - z0
    m["flange.boss_thickness"] = p.plane_at(*polar(pcd + t("flange.bolt_hole") / 2 + 1.5, a0), 1) - z_a
    m["flange.web_thickness"] = p.plane_at(*polar((od + pcd) / 2, mid), 1) - z_a
    z_sh = p.plane_at((t("flange.seat") + t("flange.shoulder_d")) / 4, 0, 1)
    m["flange.shoulder_height"] = z_sh - z_a
    m["flange.seal_face"] = z_sh - p.plane_at((t("flange.land") + t("flange.root_d")) / 4, 0, 1)
    m["flange.relief"] = z_sh - p.plane_at((t("flange.shoulder_d") + t("flange.groove_d")) / 4, 0, 1)
    z_cb = p.plane_at((t("flange.counterbore") + t("flange.spline_major")) / 4, 0, 1)
    m["flange.counterbore_depth"] = z1 - z_cb
    m["flange.pilot_step"] = z_a - p.plane_at((t("flange.pilot_d") + t("flange.pilot_d2")) / 4, 0, -1)
    if len(p.tori) != 1:
        raise Missing(f"flange: expected one raceway, found {len(p.tori)}")
    big, small, zg = p.tori[0]
    m["flange.groove_d"], m["flange.groove_r"] = 2 * (big - small), small
    m["flange.groove_axial"] = z_sh - zg
    m["_flange.centre"] = (big, zg, small)
    for key in ("od", "root_d", "land", "shoulder_d", "seat", "pilot_d", "pilot_d2", "recess_d", "counterbore"):
        m[f"flange.{key}"] = p.coaxial(t(f"flange.{key}"))
    measure_spline(t, p, m, (z_a + z_cb) / 2)


def measure_spline(t: Table, p: Part, m: dict[str, Any], z: float) -> None:
    """Teeth, minor and major diameters and space widths of the internal spline, by point classification."""
    r_mid = (t("flange.spline_major") + t("flange.spline_minor")) / 4
    n = 3600
    solid = [p.inside(r_mid * math.cos(2 * math.pi * i / n), r_mid * math.sin(2 * math.pi * i / n), z) for i in range(n)]
    starts = [i for i in range(n) if not solid[i] and solid[i - 1]]  # first sample of each space
    m["flange.spline_teeth"] = len(starts)
    if not starts:
        raise Missing("flange: no spline spaces")
    space_centres, tooth_centres = [], []
    for k, s in enumerate(starts):
        e = s
        while not solid[(e + 1) % n]:
            e += 1
        nxt = starts[(k + 1) % len(starts)] + (n if k + 1 == len(starts) else 0)
        space_centres.append(math.pi * (s + e) / n)
        tooth_centres.append(math.pi * (e + 1 + nxt - 1) / n)

    def material(a: float) -> Callable[[float], bool]:
        return lambda r: p.inside(r * math.cos(a), r * math.sin(a), z)

    minors = [2 * _bisect(material(a), t("flange.spline_minor") / 2 * 0.9, r_mid) for a in tooth_centres[:6]]
    majors = [2 * _bisect(lambda r, a=a: not material(a)(r), t("flange.spline_major") / 2 * 1.1, r_mid)
              for a in space_centres[:6]]
    m["flange.spline_minor"] = max(minors, key=lambda d: abs(d - t("flange.spline_minor")))
    m["flange.spline_major"] = max(majors, key=lambda d: abs(d - t("flange.spline_major")))

    def half_space(r: float, a: float) -> float:
        step = math.pi / 30 / t.count("flange.spline_teeth")
        hit = lambda da: p.inside(r * math.cos(a + da), r * math.sin(a + da), z)  # noqa: E731
        hi = step
        while not hit(hi):
            hi += step
        lo = -step
        while not hit(lo):
            lo -= step
        return (_bisect(hit, 0, hi) - _bisect(hit, 0, lo)) / 2

    # GB/T 3478.1 basic profile: space width pi*m/2 on the pitch circle d = m*z gives the module; the
    # involute of the pressure angle then fixes the space width near the major diameter.
    zt = len(starts)
    rp_drawing = t("flange.spline_module") * zt / 2
    w = sum(2 * rp_drawing * half_space(rp_drawing, a) for a in space_centres[:6]) / 6
    mod = 2 * w / math.pi
    rp = mod * zt / 2
    m["flange.spline_module"] = mod
    r_hi = rp + 0.7 * (t("flange.spline_major") / 2 - rp)
    half_hi = sum(half_space(r_hi, a) for a in space_centres[:6]) / 6
    inv = lambda x: math.tan(x) - x  # noqa: E731
    space_at = lambda al: math.pi / (2 * zt) + inv(math.acos(rp * math.cos(al) / r_hi)) - inv(al)  # noqa: E731
    m["flange.spline_pressure_angle"] = math.degrees(_bisect(lambda al: space_at(al) >= half_hi, math.radians(5), math.radians(45)))


def measure_outer(t: Table, p: Part, m: dict[str, Any]) -> None:
    z0, z1 = p.z_range()
    m["outer.height"] = z1 - z0
    for key in ("pilot_d", "bottom_d", "mid_bore", "land_d", "seal_bore", "flange_outline_d"):
        m[f"outer.{key}"] = p.coaxial(t(f"outer.{key}"))
    if len(p.tori) != 2:
        raise Missing(f"outer ring: expected two raceways, found {len(p.tori)}")
    (b1, s1, za), (b2, s2, zb) = p.tori
    m["outer.groove_d"] = max((2 * (b1 + s1), 2 * (b2 + s2)), key=lambda d: abs(d - t("outer.groove_d")))
    m["outer.groove_r"] = max((s1, s2), key=lambda r: abs(r - t("outer.groove_r")))
    m["outer.groove_spacing"] = zb - za
    m["count:outer.groove_d"] = m["count:outer.groove_r"] = len(p.tori)
    m["outer.groove_axial"] = za - z0
    m["_outer.centres"] = [(b1, za, s1), (b2, zb, s2)]
    m["_outer.z_top"] = z1
    pitch = t.pitch("outer.hole_thread")
    # D1 plus the diametral allowance on the modelled bore.
    minor = t("outer.hole_thread") - (5 * math.sqrt(3) / 8 - 0.08) * pitch
    holes = p.holes(minor)
    m["count:outer.hole_thread"] = len(holes)
    if len(holes) != 4:
        raise Missing(f"outer ring: expected four tapped holes, found {len(holes)}")
    m["outer.hole_pcd"] = 2 * max((math.hypot(x, y) for _, x, y in holes), key=lambda r: abs(2 * r - t("outer.hole_pcd")))
    angles = _angles(holes)
    gaps = _gaps(angles)
    # Two symmetric pairs: the pair gaps are opposite each other and the gaps between pairs are equal.
    k = min(range(4), key=lambda i: abs(gaps[(i + 1) % 4] - gaps[(i + 3) % 4]))
    pair_gaps = sorted((gaps[k], gaps[(k + 2) % 4]), reverse=True)
    m["_outer.hole_symmetry"] = abs(gaps[(k + 1) % 4] - gaps[(k + 3) % 4]) / 2
    by_angle = {round(a, 6): (x, y) for (_, x, y), a in zip(sorted(holes, key=lambda h: math.degrees(math.atan2(h[2], h[1])) % 360), angles)}
    chords = []
    for i in (k, (k + 2) % 4):
        (xa, ya), (xb, yb) = by_angle[round(angles[i], 6)], by_angle[round(angles[(i + 1) % 4], 6)]
        chords.append(math.hypot(xa - xb, ya - yb))
    chords.sort(reverse=True)
    names = sorted(("a", "b"), key=lambda s: -t(f"outer.hole_angle_{s}"))
    for s, g, c in zip(names, pair_gaps, chords):
        m[f"outer.hole_angle_{s}"] = g / 2
        m[f"outer.hole_chord_{s}"] = c
    ha = math.radians(angles[k])
    ear = t("outer.ear_radius")
    pt = ((t("outer.hole_pcd") / 2 + 0.6 * ear) * math.cos(ha), (t("outer.hole_pcd") / 2 + 0.6 * ear) * math.sin(ha))
    zf1, zf0 = p.plane_at(*pt, 1), p.plane_at(*pt, -1)
    m["_outer.zf1"] = zf1
    m["outer.flange_offset"] = z1 - zf1
    m["outer.flange_thickness"] = zf1 - zf0
    pitches = [p.pitch(x, y, d / 2 + 0.25 * pitch, zf0 + pitch, zf1 - pitch, pitch) for d, x, y in holes]
    m["_outer.pitch"] = max(pitches, key=lambda v: abs(v - pitch))
    m["outer.hole_thread"] = max((d for d, _, _ in holes), key=lambda d: abs(d - minor))
    m["_outer.minor_target"] = minor
    m["outer.seal_depth"] = z1 - p.plane_at((t("outer.land_d") + t("outer.seal_bore")) / 4, 0, 1)
    ears = [2 * r for r, x, y in p.cylinders for _, hx, hy in holes if math.hypot(x - hx, y - hy) < 1e-6 and abs(r - ear) < 1]
    if ears:
        m["outer.ear_radius"] = max(ears, key=lambda d: abs(d / 2 - ear)) / 2
        m["count:outer.ear_radius"] = len({(round(x, 6), round(y, 6)) for r, x, y in p.cylinders
                                           for _, hx, hy in holes if math.hypot(x - hx, y - hy) < 1e-6 and abs(r - ear) < 1})


def measure_inner(t: Table, p: Part, m: dict[str, Any]) -> None:
    z0, z1 = p.z_range()
    m["inner.width"] = z1 - z0
    m["_inner.z_top"] = z1
    for key in ("bore", "od", "land_d"):
        m[f"inner.{key}"] = p.coaxial(t(f"inner.{key}"))
    if len(p.tori) != 1:
        raise Missing(f"inner ring: expected one raceway, found {len(p.tori)}")
    big, small, zg = p.tori[0]
    m["inner.groove_d"], m["inner.groove_r"] = 2 * (big - small), small
    m["inner.groove_axial"] = zg - z0
    m["_inner.centre"] = (big, zg, small)


def measure_balls(t: Table, p: Part, m: dict[str, Any]) -> None:
    if not p.spheres:
        raise Missing("no balls")
    m["ball.diameter"] = max((2 * r for r, *_ in p.spheres), key=lambda d: abs(d - t("ball.diameter")))
    rows: dict[float, list] = {}
    for r, x, y, z in p.spheres:
        rows.setdefault(round(z, 4), []).append((math.hypot(x, y), z))
    m["_ball.rows"] = [sorted(v) for _, v in sorted(rows.items())]


def measure_bolts(t: Table, bolts: list[Part], m: dict[str, Any]) -> None:
    """Every bolt is measured; the value furthest from the drawing is reported."""
    from build123d import Face, GeomType

    if not bolts:
        raise Missing("no bolts in assembly")
    keys = ("head_d", "knurl_d", "neck_d", "thread", "head_thickness", "length", "knurl_length", "neck_length")
    keys += tuple(k for k in ("tip_d", "tip_angle", "knurl_span", "knurl_module") if f"bolt.{k}" in t.rows)
    seen: dict[str, list[float]] = {k: [] for k in keys}
    pitch = t.pitch("bolt.thread")
    pitches = []
    axes, lows = [], []
    for b in bolts:
        x, y = max(((cx, cy) for r, cx, cy in b.cylinders), key=lambda c: math.hypot(*c))
        axes.append((x, y))
        a = math.atan2(y, x)
        radial = lambda r: (x + r * math.cos(a + 0.4), y + r * math.sin(a + 0.4))  # noqa: E731
        for k in ("head_d", "knurl_d", "neck_d", "thread"):
            seen[k].append(b.coaxial(t(f"bolt.{k}"), x, y))
        z0, z1 = b.z_range()
        lows.append(z0)
        under = b.plane_at(*radial((t("bolt.knurl_d") + t("bolt.head_d")) / 4), -1)
        seen["head_thickness"].append(z1 - under)
        seen["length"].append(under - z0)
        faces = [Face(f) for f in _faces(b.shape)]
        crests = [f for f in faces if f.geom_type == GeomType.CYLINDER and abs(f.radius - seen["knurl_d"][-1] / 2) < EPS]
        if len(crests) < 4:
            raise Missing(f"{b.name}: no straight knurl teeth")
        band = crests[0].bounding_box()
        seen["knurl_length"].append(under - band.min.Z)
        if "knurl_span" in seen:
            seen["knurl_span"].append(band.size.Z)
        if "knurl_module" in seen:
            seen["knurl_module"].append(seen["knurl_d"][-1] / len(crests))
        shoulder = b.plane_at(*radial((t("bolt.thread") + t("bolt.neck_d")) / 4), -1)
        seen["neck_length"].append(under - shoulder)
        cones = [f.geom_adaptor() for f in faces if f.geom_type == GeomType.CONE]
        if not cones:
            raise Missing(f"{b.name}: no tip chamfer")
        cone = cones[0]
        if "tip_d" in seen:
            seen["tip_d"].append(2 * abs(z0 - cone.Apex().Z()) * math.tan(abs(cone.SemiAngle())))
        if "tip_angle" in seen:
            seen["tip_angle"].append(2 * math.degrees(abs(cone.SemiAngle())))
        chamfer_end = max(f.bounding_box().max.Z for f in faces if f.geom_type == GeomType.CONE)
        pitches.append(b.pitch(x, y, seen["thread"][-1] / 2 - pitch / 4, chamfer_end + pitch / 2, shoulder - pitch / 2, pitch))
    for k, vs in seen.items():
        m[f"bolt.{k}"] = max(vs, key=lambda v: abs(v - t(f"bolt.{k}")))
    m["_bolt.axes"], m["_bolt.low"] = axes, min(lows)
    m["_bolt.pitch"] = max(pitches, key=lambda v: abs(v - pitch))


def interference(parts: dict[str, Part]) -> dict[tuple[str, str], float]:
    """Common volume of every pair of bodies whose boxes overlap."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    boxes = {}
    for n, p in parts.items():
        b = Bnd_Box()
        BRepBndLib.Add_s(p.shape, b)
        boxes[n] = b
    out = {}
    for a, b in combinations(sorted(parts), 2):
        if boxes[a].IsOut(boxes[b]):
            continue
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(parts[a].shape, parts[b].shape).Shape(), props)
        if props.Mass() > EPS:
            out[(a, b)] = props.Mass()
    return out


NODES = {"flange": ("flange",), "outer": ("outer_ring",), "inner": ("inner_ring",), "ball": ("balls",),
         "cage": ("cage_outboard", "cage_inboard"), "seal": ("seal_outboard",), "encoder_seal": ("encoder_seal",)}


def _nodes(key: str, parts: dict[str, Part]) -> list[str]:
    return [n for n in parts if n.startswith("bolt_")] if key == "bolt" else [n for n in NODES.get(key, ()) if n in parts]


def _row(t: Table, part: str, **kw) -> dict[str, Any]:
    info = t.parts.get(part, {})
    base = {"id": "", "role": None, "part": part, "partName": info.get("name", "总装" if part == "asm" else part),
            "feature": "", "text": "", "nominal": None, "lower": None, "upper": None, "model": None, "deviation": None,
            "status": "not_checked", "note": ""}
    return base | kw


def _judge(v: float, lo: float, hi: float) -> str:
    return "pass" if lo - EPS <= v <= hi + EPS else "fail"


def check(t: Table, step: str | Path) -> dict[str, Any]:
    parts = load(step)
    m: dict[str, Any] = {}
    notes: dict[str, str] = {}
    bolts = [p for n, p in sorted(parts.items()) if n.startswith("bolt_")]
    for key, fn in (("flange", lambda: measure_flange(t, parts["flange"], m)),
                    ("outer", lambda: measure_outer(t, parts["outer_ring"], m)),
                    ("inner", lambda: measure_inner(t, parts["inner_ring"], m)),
                    ("ball", lambda: measure_balls(t, parts["balls"], m)),
                    ("bolt", lambda: measure_bolts(t, bolts, m))):
        try:
            fn()
        except (Missing, KeyError) as e:
            notes[key] = f"measurement stopped: {e}"
    derived = derived_rows(t, parts, m)
    assumptions = t.assumptions()
    rows = []
    for role, r in t.rows.items():
        part = role.split(".")[0]
        tol = r["tolerance"]
        row = _row(t, part, id=r["id"], role=role, feature=r["feature"], text=r["text"], nominal=r["nominal"],
                   lower=tol and tol["lower"], upper=tol and tol["upper"])
        if t.parts.get(part, {}).get("placeholder"):
            row["note"] = "placeholder part without a drawing"
        elif role in ("outer.hole_thread", "bolt.thread") and role in m:
            pitch = m[f"_{part}.pitch"]
            diameter = m["_outer.minor_target"] if part == "outer" else t(role)
            matches = abs(pitch - t.pitch(role)) < 0.002 and abs(m[role] - diameter) < 0.002
            if part == "outer" and m["count:outer.hole_thread"] != r["quantity"]:
                matches = False
            row.update(model=f"P={pitch:.4f} mm", status="info" if matches else "fail")
        elif role == "bolt.knurl_module" and role in m:
            row.update(model=m[role], status="info", note="Effective crest diameter / tooth count; module tolerance not checked")
        elif role in m:
            v = m[role]
            row.update(model=v, deviation=v - r["nominal"])
            if tol is None and r["unit"] == "count":
                row["status"] = "pass" if abs(v - r["nominal"]) < EPS else "fail"
            elif tol is None:
                row.update(status="info", note="no tolerance on the drawing")
            else:
                lo, hi = t.limits(role)
                row["status"] = _judge(v, lo, hi)
            n = m.get(f"count:{role}")
            if n is not None and r["quantity"] > 1 and n != r["quantity"]:
                row.update(status="fail", note=f"{n} found, {r['quantity']} on the drawing")
        else:
            row.update(status="fail", note=notes.get(part, "feature not found in the STEP model"))
        if role in assumptions:
            row["assumption"] = assumptions[role]
            row["note"] = f"{assumptions[role]}; {row['note']}".rstrip("; ")
        if role in t.model_values:
            c = t.model_values[role]
            row["note"] = f"modelled at {c['value']:g}, not mid-tolerance: {c['reason']}; {row['note']}".rstrip("; ")
        if r["id"] in t.open:
            row["note"] = f"open clarification {t.open[r['id']]}; {row['note']}".rstrip("; ")
        rows.append(row)
    bound = {r["id"] for r in t.rows.values()}
    rows += [_row(t, "", id=r["id"], feature=r["feature"], text=r["text"], nominal=r["nominal"], note="not used by the hub model")
             for r in t.data["rows"] if r["id"] not in bound]
    rows += derived
    for key, info in t.parts.items():
        if info["placeholder"] and not any(g["drawing"] == info["code"] for g in t.data["gaps"]):
            rows.append(_row(t, key, id=f"placeholder:{info['code']}", feature="all dimensions", text=info["name"],
                             note="not modelled from its drawing; simplified placeholder geometry, unverified."))
    for g in t.data["gaps"]:
        key = next((k for k, i in t.parts.items() if i["code"] == g["drawing"]), "")
        rows.append(_row(t, key, id=g["id"], feature="all dimensions", text=g.get("name", ""),
                         note=g["reason"]))
    summary = {s: sum(r["status"] == s for r in rows) for s in ("pass", "fail", "not_checked", "info")}
    return {"format": "forgespec.drawing-check/0", "title": t.binding.get("title"), "step": Path(step).name,
            "provisional": t.provisional, "openClarifications": sorted(set(t.open.values())),
            "modelChoices": t.model_values,
            "ok": summary["fail"] == 0, "summary": summary, "rows": rows}


def derived_rows(t: Table, parts: dict[str, Part], m: dict[str, Any]) -> list[dict]:
    """Rows computed from several measured features: ball rows, fits, quantities, interference, stack."""
    out: list[dict] = []
    if all(k in m for k in ("_flange.centre", "_inner.centre", "_outer.centres", "_ball.rows", "ball.diameter")):
        rb = m["ball.diameter"] / 2
        play_rows = []
        for i, ((bi, zi, si), (bo, zo, so)) in enumerate(zip([m["_flange.centre"], m["_inner.centre"]], m["_outer.centres"])):
            (rc, zc), angle, _ = row_geometry((bi, zi), (bo, zo), si, so, rb)
            play_rows.append(((bi, zi), (bo, zo), si, so, rb))
            measured = m["_ball.rows"][i] if i < len(m["_ball.rows"]) else []
            dev = max((math.hypot(r - rc, z - zc) for r, z in measured), default=math.inf)
            out.append(_row(t, "ball", id=f"derived:ball_row:{i + 1}", feature="ball centres vs raceways",
                            text=f"pitch Ø{2 * rc:.3f}, contact angle {angle:.2f}°", nominal=0.0, lower=0.0, upper=0.005,
                            model=dev, deviation=dev, status=_judge(dev, 0, 0.005),
                            note="ball centres measured against the position the measured raceway curvature centres give"))
        m["asm.axial_play"] = axial_play(play_rows)[0]
    if "_outer.zf1" in m and "_flange.z_a" in m:
        m["asm.flange_to_outer_face"] = m["_outer.zf1"] - m["_flange.z_a"]
    if "_outer.z_top" in m and "_inner.z_top" in m:
        m["asm.inner_sink"] = m["_outer.z_top"] - m["_inner.z_top"]
    if "_bolt.low" in m and "_flange.z_a" in m:
        m["asm.bolt_projection"] = m["_flange.z_a"] - m["_bolt.low"]
    if "_flange.holes" in m and "_bolt.axes" in m:
        dev = max(min(math.hypot(x - hx, y - hy) for _, hx, hy in m["_flange.holes"]) for x, y in m["_bolt.axes"])
        out.append(_row(t, "bolt", id="derived:bolt_axes", feature="bolt axes on flange hole axes", nominal=0.0, lower=0.0,
                        upper=0.01, model=dev, deviation=dev, status=_judge(dev, 0, 0.01)))
    if "_flange.bolt_spacing" in m:
        v = m["_flange.bolt_spacing"]
        row = _row(t, "flange", id="derived:bolt_spacing", feature="equal hole spacing error (deg)", nominal=0.0,
                   model=v, deviation=v)
        if t.rows["flange.bolt_pcd"]["tolerance"]:
            tol = math.degrees((t.limits("flange.bolt_pcd")[1] - t("flange.bolt_pcd")) / t("flange.bolt_pcd"))
            row.update(lower=0.0, upper=tol, status=_judge(v, 0, tol), note="tolerance from the pitch circle tolerance")
        else:
            row.update(status="info", note="pitch circle has no tolerance in the table")
        out.append(row)
    if "_outer.hole_symmetry" in m:
        v = m["_outer.hole_symmetry"]
        out.append(_row(t, "outer", id="derived:hole_symmetry", feature="hole pairs symmetric about the centre line (deg)",
                        nominal=0.0, lower=0.0, upper=0.5, model=v, deviation=v, status=_judge(v, 0, 0.5)))
    # Press fits the assembly declares (binding), with limits from both rows; clearance = hole - shaft.
    press = set()
    candidates = {(f["hole"], f["shaft"]): f for f in t.data["fits"]}
    for hole, shaft in t.fits:
        h, s_ = t.rows[hole], t.rows[shaft]
        (hlo, hhi), (slo, shi) = t.limits(hole), t.limits(shaft)
        lo, hi = hlo - shi, hhi - slo
        row = _row(t, "asm", id=f"fit:{h['id']}~{s_['id']}", feature="fit (hole - shaft)", text=f"{h['text']} / {s_['text']}",
                   nominal=0.0, lower=lo, upper=hi)
        note = "limits from both rows" + ("; matches the table's fit candidate" if (h["id"], s_["id"]) in candidates else "")
        if h["tolerance"] is None or s_["tolerance"] is None:
            note = "a row has no tolerance; " + note
        if hole in m and shaft in m:
            v = m[hole] - m[shaft]
            row.update(model=v, deviation=v, status=_judge(v, lo, hi), note=note)
        else:
            row.update(status="fail", note="fit features not measured")
        if hi < 0:
            press.add(frozenset((hole.split(".")[0], shaft.split(".")[0])))
        out.append(row)
    declared = {(t.rows[h]["id"], t.rows[s_]["id"]) for h, s_ in t.fits}
    for (hole, shaft), f in candidates.items():
        if (hole, shaft) not in declared:
            out.append(_row(t, "asm", id=f"fit:{hole}~{shaft}", feature=f"{f['kind']} fit candidate", nominal=f["nominal"],
                            lower=f["minClearance"], upper=f["maxClearance"], note="table candidate; the hub model does not mate these rows"))
    for key, info in t.parts.items():
        n = len(m.get("_ball.rows", [])) and sum(len(r) for r in m["_ball.rows"]) if key == "ball" else len(_nodes(key, parts))
        out.append(_row(t, key, id=f"bom:{info['code']}", feature="quantity", text=info["name"], nominal=info["qty"],
                        lower=0, upper=0, model=n, deviation=n - info["qty"], status="pass" if n == info["qty"] else "fail",
                        note="bodies in the STEP model vs the parts list"))
    node_part = {n: k for k in list(NODES) + ["bolt"] for n in _nodes(k, parts)}
    clashes = interference(parts)
    bad = {k: v for k, v in clashes.items() if frozenset((node_part.get(k[0]), node_part.get(k[1]))) not in press}
    out.append(_row(t, "asm", id="derived:interference", feature="overlap outside the table's interference fits",
                    nominal=0.0, lower=0.0, upper=0.0, model=sum(bad.values()), deviation=sum(bad.values()),
                    status="pass" if not bad else "fail",
                    note="; ".join(f"{a} ∩ {b}: {v:.4f} mm³" for (a, b), v in sorted(bad.items())) or
                    f"{len(clashes)} overlaps, all at interference fits"))
    return out


def write(report: dict[str, Any], out: str | Path) -> None:
    out = Path(out)
    (out / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "check.md").write_text(markdown(report) + "\n", encoding="utf-8")


STATUS = {"pass": "通过", "fail": "不通过", "not_checked": "未检查", "info": "参考"}


def _num(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    return f"{v:.4f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [f"# 图纸对比校核：{report.get('title') or ''}", ""]
    if report.get("provisional"):
        lines += [f"**临时结果**：读数表未确认，{len(report['openClarifications'])} 项澄清未解决，所有数值都待定。", ""]
    for role, c in report.get("modelChoices", {}).items():
        lines += [f"**建模取值**：{role} 按 {c['value']:g} 建模，不是公差带中值。{c['reason']}", ""]
    lines += [f"通过 {s['pass']}，不通过 {s['fail']}，未检查 {s['not_checked']}，参考 {s['info']}。", "",
             "| 行 | 零件 | 图纸标注 | 图纸值 | 上偏差 | 下偏差 | 模型值 | 偏差 | 结果 | 说明 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in report["rows"]:
        lines.append(f"| {r['id']} | {r['partName']} | {r['text']} | {_num(r['nominal'])} | {_num(r['upper'])} | "
                     f"{_num(r['lower'])} | {_num(r['model'])} | {_num(r['deviation'])} | {STATUS[r['status']]} | {r['note']} |")
    return "\n".join(lines)
