"""Custom part families: parameter schemas, hole layouts, expected bounding boxes and generators.

A family declares which params exist, which are required, and which defaults apply. The
analysis module fills derived values (clearance holes, counterbores) and reports gaps; the
generators only run once every required param has a value.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from . import mechanisms as M

Values = dict[str, Any]


@dataclass
class ParamSpec:
    name: str
    label: str
    unit: str | None = "mm"
    kind: str = "num"  # "num" | "str" | "int"
    required: bool | Callable[[Values], bool] = False
    default: Any = None
    choices: tuple[str, ...] | None = None
    options: Callable[[Values], list[tuple[str, str, bool]]] | None = None  # (label, value, recommended)

    def is_required(self, values: Values) -> bool:
        return self.required(values) if callable(self.required) else bool(self.required)


@dataclass
class HoleFrame:
    """A hole in part-local coordinates: entry point on the surface and unit direction into material."""

    pos: tuple[float, float, float]
    dir: tuple[float, float, float]
    depth: float
    seat: float = 0.0  # where a screw head seats, measured from the entry along dir (mechanism counterbores)


@dataclass
class Family:
    name: str
    title: str
    params: list[ParamSpec]
    thickness_param: str | None = None  # material thickness along the hole axis (clamp length)
    hole_interfaces: tuple[str, ...] = ()
    planes: dict[str, tuple[str, float]] = field(default_factory=dict)  # name -> (axis sign, param or 0)
    mechanism: Any = None  # mechanisms.Mechanism for the larger-assembly families


HOLE_PATTERNS = ("none", "corners", "bolt_circle", "match")  # match: holes follow the fasteners of a mated part
HOLE_TYPES = ("clearance", "counterbore", "countersink", "tapped")


def _has_holes(v: Values) -> bool:
    return v.get("hole_pattern") not in (None, "none")


def _size_options(v: Values) -> list[tuple[str, str, bool]]:
    # A stated clearance hole (e.g. Ø11 read from a drawing) picks its ISO 273 medium size, else M6.
    sizes = ["M4", "M5", "M6", "M8"]
    rec = "M6"
    try:
        clr = float(v.get("clearance_diameter_mm") or 0)
    except (TypeError, ValueError):
        clr = 0
    if clr:
        from . import standards as S

        table = S.table()["rules"]["iso273_clearance"]["table"]
        rec = min(table, key=lambda s: abs(table[s]["medium"] - clr))
        i = list(table).index(rec)
        sizes = list(table)[max(0, i - 1) : i + 2]
    return [(s, s, s == rec) for s in sizes]


def _hole_type_options(_: Values) -> list[tuple[str, str, bool]]:
    return [
        ("沉孔（内六角螺钉头埋入）", "counterbore", True),
        ("通孔（螺钉头露出）", "clearance", False),
        ("沉头孔（GB/T 68、GB/T 70.3 沉头螺钉头部平齐）", "countersink", False),
        ("螺纹孔", "tapped", False),
    ]


def _hole_specs(default_pattern: str, patterns: tuple[str, ...] = HOLE_PATTERNS) -> list[ParamSpec]:
    return [
        ParamSpec("hole_pattern", "孔布局", None, "str", default=default_pattern, choices=patterns),
        ParamSpec("hole_size", "孔对应螺纹规格", None, "str", required=_has_holes, options=_size_options),
        ParamSpec("hole_type", "孔类型", None, "str", default="clearance", choices=HOLE_TYPES, options=_hole_type_options),
        ParamSpec(
            "hole_count",
            "孔数",
            None,
            "int",
            required=lambda v: v.get("hole_pattern") == "bolt_circle",
            options=lambda v: [("4", "4", False), ("6", "6", True), ("8", "8", False)],
        ),
    ]


def _edge_required(v: Values) -> bool:
    return v.get("hole_pattern") == "corners"


def _pcd_required(v: Values) -> bool:
    return v.get("hole_pattern") == "bolt_circle"


def _pcd_options(v: Values) -> list[tuple[str, str, bool]]:
    od = v.get("outer_diameter_mm") or min(v.get("length_mm") or 0, v.get("width_mm") or 0)
    bore = v.get("bore_diameter_mm") or v.get("center_bore_diameter_mm") or 0
    if not od:
        return []
    rec = round((od + bore) / 2 / 5) * 5 or round(od * 0.7)
    return [(f"{rec - 5:g} mm", f"{rec - 5:g}", False), (f"{rec:g} mm", f"{rec:g}", True), (f"{rec + 5:g} mm", f"{rec + 5:g}", False)]


BLOCK_PARAMS = [
    ParamSpec("length_mm", "长度", required=True),
    ParamSpec("width_mm", "宽度", required=True),
    ParamSpec("height_mm", "高度", required=True),
    *_hole_specs("none"),
    ParamSpec("edge_distance_mm", "孔心距边", required=_edge_required),
    ParamSpec("bolt_circle_diameter_mm", "孔分布圆直径", required=_pcd_required, options=_pcd_options),
    ParamSpec("center_bore_diameter_mm", "中心孔直径", default=0),
    ParamSpec("pin_diameter_mm", "定位销孔直径（GB/T 117 圆锥销小端 d）"),
]

PLATE_PARAMS = [p if p.name != "height_mm" else ParamSpec("thickness_mm", "厚度", required=True) for p in BLOCK_PARAMS]

FLANGE_PARAMS = [
    ParamSpec("outer_diameter_mm", "外径", required=True),
    ParamSpec("thickness_mm", "厚度", required=True),
    ParamSpec("bore_diameter_mm", "中心孔直径", required=True),
    *_hole_specs("bolt_circle", ("none", "bolt_circle", "match")),
    ParamSpec("bolt_circle_diameter_mm", "孔分布圆直径", required=_pcd_required, options=_pcd_options),
    ParamSpec("hub_profile", "凸台形状", unit=None, kind="str", choices=("raised", "plain")),
    ParamSpec("hub_diameter_mm", "凸台直径", default=0, required=lambda v: v.get("hub_profile") == "raised"),
    ParamSpec("hub_height_mm", "凸台高度", default=0, required=lambda v: v.get("hub_profile") == "raised"),
]

SHAFT_PARAMS = [
    ParamSpec("diameter_mm", "直径", required=True),
    ParamSpec("length_mm", "长度", required=True),
    ParamSpec("chamfer_mm", "端部倒角", default=0.5),
]

SPACER_PARAMS = [
    ParamSpec("outer_diameter_mm", "外径", required=True),
    ParamSpec("inner_diameter_mm", "内径", required=True),
    ParamSpec("length_mm", "长度", required=True),
]

BRACKET_PARAMS = [
    ParamSpec("width_mm", "宽度", required=True),
    ParamSpec("base_length_mm", "底边长度", required=True),
    ParamSpec("height_mm", "立边高度", required=True),
    ParamSpec("thickness_mm", "板厚", required=True),
    ParamSpec("hole_pattern", "孔布局", None, "str", default="none", choices=("none", "per_leg")),
    ParamSpec("hole_size", "孔对应螺纹规格", None, "str", required=_has_holes, options=_size_options),
    ParamSpec("hole_type", "孔类型", None, "str", default="clearance", choices=HOLE_TYPES, options=_hole_type_options),
    ParamSpec("holes_per_leg", "每边孔数", None, "int", default=2),
    ParamSpec("edge_distance_mm", "孔心距侧边", required=_has_holes),
]

FAMILIES: dict[str, Family] = {
    "block": Family("block", "Rectangular block", BLOCK_PARAMS, "height_mm", ("holes",)),
    "plate": Family("plate", "Rectangular plate", PLATE_PARAMS, "thickness_mm", ("holes",)),
    "flange": Family("flange", "Round flange", FLANGE_PARAMS, "thickness_mm", ("holes",)),
    "shaft": Family("shaft", "Plain cylindrical shaft", SHAFT_PARAMS),
    "spacer": Family("spacer", "Tubular spacer", SPACER_PARAMS, "length_mm", ("bore",)),
    "bracket": Family("bracket", "L bracket", BRACKET_PARAMS, "thickness_mm", ("base_holes", "upright_holes")),
}
for _name, _m in M.specs(ParamSpec).items():
    FAMILIES[_name] = Family(_name, _m.title, _m.params, hole_interfaces=_m.hole_names, mechanism=_m)

# One coherent set of typical sizes per base family, used only for an unscaled photo reverse survey
# (DesignSpec.estimated). The service fills every missing required dimension from here instead of
# asking, so the same photos always produce the same part. The user can change any of them afterwards.
TYPICAL_SIZES: dict[str, dict[str, Any]] = {
    "block": {"length_mm": 100, "width_mm": 60, "height_mm": 20, "edge_distance_mm": 10, "bolt_circle_diameter_mm": 70, "hole_size": "M6", "hole_count": 4},
    "plate": {"length_mm": 100, "width_mm": 60, "thickness_mm": 10, "edge_distance_mm": 10, "bolt_circle_diameter_mm": 70, "hole_size": "M6", "hole_count": 4},
    "flange": {"outer_diameter_mm": 120, "thickness_mm": 16, "bore_diameter_mm": 40, "bolt_circle_diameter_mm": 90, "hole_size": "M10", "hole_count": 6, "hub_diameter_mm": 64, "hub_height_mm": 20},
    "shaft": {"diameter_mm": 30, "length_mm": 60},
    "spacer": {"outer_diameter_mm": 50, "inner_diameter_mm": 30, "length_mm": 20},
    "bracket": {"width_mm": 60, "base_length_mm": 80, "height_mm": 60, "thickness_mm": 8, "edge_distance_mm": 15, "hole_size": "M6", "holes_per_leg": 2},
}

FAMILY_ALIASES = {
    "mounting_block": "block",
    "box": "block",
    "base_plate": "plate",
    "mounting_plate": "plate",
    "l_bracket": "bracket",
    "angle_bracket": "bracket",
    "sleeve": "spacer",
    "bushing": "spacer",
    "pin": "shaft",
    "rod": "shaft",
    "disc": "flange",
    "nacelle": "casing",
    "engine_casing": "casing",
    "fan": "blade_disk",
    "rotor": "blade_disk",
    "compressor_stage": "blade_disk",
    "turbine_stage": "blade_disk",
    "cylinder_block": "engine_block",
    "crank": "crankshaft",
    "conrod": "connecting_rod",
    "con_rod": "connecting_rod",
    "cam": "camshaft",
    "tire": "wheel",
    "hub_motor": "motor",
    "gimbal_yoke": "gimbal",
    "leg": "five_bar_leg",
    "five_bar": "five_bar_leg",
}


def resolve_family(name: str) -> str | None:
    key = (name or "").strip().lower().replace(" ", "_").replace("-", "_")
    if key in FAMILIES:
        return key
    return FAMILY_ALIASES.get(key)


def part_height(family: str, v: Values) -> float:
    if family in ("block",):
        return float(v["height_mm"])
    if family in ("plate", "flange"):
        return float(v["thickness_mm"])
    return 0.0


def hole_frames(family: str, v: Values) -> dict[str, list[HoleFrame]]:
    """Hole entry frames per hole interface, in part-local coordinates."""
    frames: dict[str, list[HoleFrame]] = {}
    sets = hole_sets(family, v)
    if sets:
        return {n: [HoleFrame(p, d, h.depth, h.seat) for p, d in h.pts] for n, h in sets.items()}
    if family == "spacer":
        length = float(v["length_mm"])
        return {"bore": [HoleFrame((0, 0, length), (0, 0, -1), length)]}
    if family in ("block", "plate") and v.get("pin_diameter_mm"):
        top = part_height(family, v)
        x = pin_hole_x(v)
        frames["pin_holes"] = [HoleFrame((s * x, 0.0, top), (0, 0, -1), top) for s in (1, -1)]
    pattern = v.get("hole_pattern")
    if pattern in (None, "none", "match"):
        return frames
    if family in ("block", "plate", "flange"):
        top = part_height(family, v)
        pts: list[tuple[float, float]] = []
        if pattern == "corners" and family != "flange":
            dx = float(v["length_mm"]) / 2 - float(v["edge_distance_mm"])
            dy = float(v["width_mm"]) / 2 - float(v["edge_distance_mm"])
            pts = [(dx, dy), (-dx, dy), (-dx, -dy), (dx, -dy)]
        elif pattern == "bolt_circle":
            n = int(v["hole_count"])
            r = float(v["bolt_circle_diameter_mm"]) / 2
            pts = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]
        frames["holes"] = [HoleFrame((x, y, top), (0, 0, -1), top) for x, y in pts]
    elif family == "bracket":
        t = float(v["thickness_mm"])
        w = float(v["width_mm"])
        e = float(v["edge_distance_mm"])
        n = int(v.get("holes_per_leg") or 2)
        ys = [0.0] if n == 1 else [w / 2 - e - i * (w - 2 * e) / (n - 1) for i in range(n)]
        bx = t + (float(v["base_length_mm"]) - t) / 2
        uz = t + (float(v["height_mm"]) - t) / 2
        frames["base_holes"] = [HoleFrame((bx, y, t), (0, 0, -1), t) for y in ys]
        frames["upright_holes"] = [HoleFrame((t, y, uz), (-1, 0, 0), t) for y in ys]
    return frames


def pin_hole_x(v: Values) -> float:
    """Two locating pin holes on the X centre line, as far apart as the screw holes: x = +-(L/2 - e), or
    2 pin diameters in from the ends without corner holes (simplified, labelled: no handbook table places
    them)."""
    e = v.get("edge_distance_mm") if v.get("hole_pattern") == "corners" else None
    return float(v["length_mm"]) / 2 - float(e if e is not None else 2 * float(v["pin_diameter_mm"]))


def hole_sets(family: str | None, v: Values) -> dict[str, Any]:
    """Typed bolt holes of a mechanism family (engine.HoleSet: size, clearance/counterbore/tapped, depth)."""
    fam = FAMILIES.get(family or "")
    if not fam or not fam.mechanism or not fam.mechanism.holes:
        return {}
    try:
        return fam.mechanism.holes(v)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return {}


def hole_count(family: str, v: Values) -> int:
    try:
        return sum(len(f) for f in hole_frames(family, v).values())
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return 0


def part_frames(family: str, v: Values) -> dict[str, tuple[str, list[M.Frame]]]:
    """Interface frames (type, frames) in part-local coordinates; mates align these."""
    fam = FAMILIES[family]
    if fam.mechanism:
        return fam.mechanism.frames(v)
    out: dict[str, tuple[str, list[M.Frame]]] = {}
    if family in ("block", "plate"):
        h = part_height(family, v)
        out.update(M.box_faces(float(v["length_mm"]), float(v["width_mm"]), 0, h))
        out["axis"] = ("axis", [M.Frame((0, 0, 0), M.UP, M.PX)])
        if v.get("center_bore_diameter_mm"):
            out["bore"] = ("hole", [M.Frame((0, 0, h), M.UP, M.PX)])
    elif family == "flange":
        top = part_height(family, v) + float(v.get("hub_height_mm") or 0)
        out["top"] = ("plane", [M.Frame((0, 0, top), M.UP, M.PX)])
        out["bottom"] = ("plane", [M.Frame((0, 0, 0), M.DOWN, M.PX)])
        out["axis"] = ("axis", [M.Frame((0, 0, 0), M.UP, M.PX)])
        out["bore"] = ("hole", [M.Frame((0, 0, top), M.UP, M.PX)])
    elif family in ("shaft", "spacer"):
        length = float(v["length_mm"])
        out["axis"] = ("axis", [M.Frame((0, 0, 0), M.UP, M.PX)])  # starts at the bottom face: offset = distance along the part
        out["top"] = ("plane", [M.Frame((0, 0, length), M.UP, M.PX)])
        out["bottom"] = ("plane", [M.Frame((0, 0, 0), M.DOWN, M.PX)])
    elif family == "bracket":
        out["bottom"] = ("plane", [M.Frame((float(v["base_length_mm"]) / 2, 0, 0), M.DOWN, M.PX)])
        out["upright_face"] = ("face", [M.Frame((0, 0, float(v["height_mm"]) / 2), (-1, 0, 0), M.UP)])
    for name, holes in hole_frames(family, v).items():
        out[name] = ("hole", [M.Frame(h.pos, tuple(-c for c in h.dir), M.PX if abs(h.dir[2]) > 0.5 else M.UP) for h in holes])
    return out


def interfaces(family: str, v: Values) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name, h in hole_sets(family, v).items():
        from . import standards as S

        out.append({"name": name, "type": "thread" if h.type == "tapped" else "hole", "value": None if h.type == "tapped" else S.reamed_hole(h.size) if h.type == "reamed" else (h.diameter or S.clearance_hole(h.size)),
                    "rule": f"{len(h.pts)} x {h.type} {h.size}"})
    for name in () if hole_sets(family, v) else FAMILIES[family].hole_interfaces:
        frames = hole_frames(family, v).get(name) if all(v.get(p.name) is not None for p in FAMILIES[family].params if p.is_required(v)) else None
        if v.get("hole_pattern") == "match":
            out.append({"name": name, "type": "hole", "value": v.get("clearance_diameter_mm"), "rule": f"{v.get('hole_size')} holes located by the fasteners of the mated part"})
        elif frames:
            size = v.get("clearance_diameter_mm") or v.get("tap_drill_diameter_mm") or v.get("inner_diameter_mm")
            rule = f"{len(frames)} x {v.get('hole_type') or 'bore'}" + (f" for {v.get('hole_size')}" if v.get("hole_size") else "")
            out.append({"name": name, "type": "thread" if v.get("hole_type") == "tapped" else "hole", "value": float(size) if size else None, "rule": rule})
    listed = {i["name"] for i in out}
    for name, (typ, frames) in part_frames(family, v).items():
        if name not in listed:
            rule = f"{len(frames)} frames" if len(frames) > 1 else None
            out.append({"name": name, "type": typ, **({"rule": rule} if rule else {})})
    return out


def expected_bbox(family: str, v: Values) -> tuple[float | None, float | None, float | None]:
    """Expected size along local X, Y, Z; None means the axis is not checked."""
    if FAMILIES[family].mechanism:
        return FAMILIES[family].mechanism.bbox(v)
    if family == "block":
        return float(v["length_mm"]), float(v["width_mm"]), float(v["height_mm"])
    if family == "plate":
        return float(v["length_mm"]), float(v["width_mm"]), float(v["thickness_mm"])
    if family == "flange":
        od = float(v["outer_diameter_mm"])
        return od, od, float(v["thickness_mm"]) + float(v.get("hub_height_mm") or 0)
    if family == "shaft":
        d = float(v["diameter_mm"])
        return d, d, float(v["length_mm"])
    if family == "spacer":
        d = float(v["outer_diameter_mm"])
        return d, d, float(v["length_mm"])
    if family == "bracket":
        return float(v["base_length_mm"]), float(v["width_mm"]), float(v["height_mm"])
    raise KeyError(family)


def generate(family: str, v: Values):
    """Build the part solid in local coordinates with build123d."""
    if FAMILIES[family].mechanism:
        shape = FAMILIES[family].mechanism.gen(v)
        # bd_warehouse attaches a PBR material and colour (alloy steel: near-black, metallic 1) that
        # export_gltf writes into the GLB, so gears rendered black in the viewer. Custom parts use the
        # viewer's default shading.
        shape.material = None
        shape.color = None
        return shape
    from build123d import Align, Box, Cylinder, Location, Rot, chamfer

    def through_holes(body, frames: list[HoleFrame]):
        for f in frames:
            x, y, z = f.pos
            if f.dir == (0, 0, -1):
                loc = Location((x, y, z))
                rot = Rot(0, 0, 0)
            else:
                loc = Location((x, y, z))
                rot = Rot(0, 90, 0)  # local -Z becomes -X
            hole_d = v.get("tap_drill_diameter_mm") if v.get("hole_type") == "tapped" else v.get("clearance_diameter_mm")
            body -= loc * rot * Cylinder(float(hole_d) / 2, f.depth, align=(Align.CENTER, Align.CENTER, Align.MAX))
            if v.get("hole_type") == "counterbore" and v.get("counterbore_diameter_mm") and f.dir == (0, 0, -1):
                body -= loc * Cylinder(
                    float(v["counterbore_diameter_mm"]) / 2,
                    float(v["counterbore_depth_mm"]),
                    align=(Align.CENTER, Align.CENTER, Align.MAX),
                )
            if v.get("hole_type") == "countersink" and v.get("countersink_diameter_mm") and f.dir == (0, 0, -1):
                from . import standards as S

                body -= loc * countersink_cut(float(v["countersink_diameter_mm"]), float(v["countersink_depth_mm"]), S.thread(v["hole_size"])["d"], float(hole_d))
        return body

    frames = hole_frames(family, v)
    if family in ("block", "plate"):
        h = float(v["height_mm"] if family == "block" else v["thickness_mm"])
        body = Box(float(v["length_mm"]), float(v["width_mm"]), h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        bore = float(v.get("center_bore_diameter_mm") or 0)
        if bore:
            body -= Cylinder(bore / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        for f in frames.get("pin_holes", []):  # straight at d; the 1:50 reamed taper is not modelled (simplified, labelled)
            body -= Location(f.pos) * Cylinder(float(v["pin_diameter_mm"]) / 2, f.depth, align=(Align.CENTER, Align.CENTER, Align.MAX))
        return through_holes(body, frames.get("holes", []))
    if family == "flange":
        t = float(v["thickness_mm"])
        body = Cylinder(float(v["outer_diameter_mm"]) / 2, t, align=(Align.CENTER, Align.CENTER, Align.MIN))
        hub_h = float(v.get("hub_height_mm") or 0)
        if hub_h and float(v.get("hub_diameter_mm") or 0):
            body += Location((0, 0, t)) * Cylinder(float(v["hub_diameter_mm"]) / 2, hub_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        body -= Cylinder(float(v["bore_diameter_mm"]) / 2, t + hub_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        return through_holes(body, frames.get("holes", []))
    if family == "shaft":
        body = Cylinder(float(v["diameter_mm"]) / 2, float(v["length_mm"]), align=(Align.CENTER, Align.CENTER, Align.MIN))
        c = float(v.get("chamfer_mm") or 0)
        if c > 0:
            body = chamfer(body.edges(), c)
        return body
    if family == "spacer":
        length = float(v["length_mm"])
        body = Cylinder(float(v["outer_diameter_mm"]) / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
        return body - Cylinder(float(v["inner_diameter_mm"]) / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if family == "bracket":
        t = float(v["thickness_mm"])
        w = float(v["width_mm"])
        body = Box(float(v["base_length_mm"]), w, t, align=(Align.MIN, Align.CENTER, Align.MIN))
        body += Box(t, w, float(v["height_mm"]), align=(Align.MIN, Align.CENTER, Align.MIN))
        body = through_holes(body, frames.get("base_holes", []))
        return through_holes(body, frames.get("upright_holes", []))
    raise KeyError(family)


def countersink_cut(dk: float, k: float, d: float, clearance: float):
    """The envelope of a 90 degree countersunk head of thread d: a rim of dk down to k - (dk - d) / 2, then
    the 45 degree cone from dk narrowing to the clearance hole, from z = 0 down."""
    from build123d import Align, Cone, Cylinder, Location

    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    rim = max(k - (dk - d) / 2, 0.0)
    cut = Cone(clearance / 2, dk / 2, (dk - clearance) / 2, align=mx)  # bottom_radius is at -Z
    return Cylinder(dk / 2, rim, align=mx) + Location((0, 0, -rim)) * cut if rim else cut


BASE_INTERFACES = {
    "block": "top, bottom, front/back (+-X), left/right (+-Y) faces with outward normals; axis (bottom centre, +Z); holes; pin_holes (two, with pin_diameter_mm)",
    "plate": "top, bottom, front/back (+-X), left/right (+-Y) faces with outward normals; axis (bottom centre, +Z); holes; pin_holes (two, with pin_diameter_mm)",
    "flange": "top, bottom, axis (bottom centre, +Z), bore, holes",
    "shaft": "axis (starts at the bottom end, +Z along the shaft; offset = distance along it), top, bottom",
    "spacer": "axis (starts at the bottom end), bore (screws seat on the top), top, bottom",
    "bracket": "bottom (base underside), upright_face, base_holes, upright_holes",
}


def catalog() -> list[dict[str, Any]]:
    """Family schemas for the lookup tool."""
    return [
        {
            "family": f.name,
            "title": f.title,
            "hole_interfaces": list(f.hole_interfaces),
            "interfaces": f.mechanism.describe if f.mechanism else BASE_INTERFACES.get(f.name, ""),
            "params": [
                {
                    "name": p.name,
                    "label": p.label,
                    "unit": p.unit,
                    "type": p.kind,
                    "required": "conditional" if callable(p.required) else p.required,
                    "default": p.default,
                    "choices": list(p.choices) if p.choices else None,
                }
                for p in f.params
            ],
        }
        for f in FAMILIES.values()
    ]
