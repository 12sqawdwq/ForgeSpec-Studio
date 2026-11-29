"""Custom part families: parameter schemas, hole layouts, expected bounding boxes and generators.

A family declares which params exist, which are required, and which defaults apply. The
analysis module fills derived values (clearance holes, counterbores) and reports gaps; the
generators only run once every required param has a value.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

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


@dataclass
class Family:
    name: str
    title: str
    params: list[ParamSpec]
    thickness_param: str | None = None  # material thickness along the hole axis (clamp length)
    hole_interfaces: tuple[str, ...] = ()
    planes: dict[str, tuple[str, float]] = field(default_factory=dict)  # name -> (axis sign, param or 0)


HOLE_PATTERNS = ("none", "corners", "bolt_circle", "match")  # match: holes follow the fasteners of a mated part
HOLE_TYPES = ("clearance", "counterbore", "tapped")


def _has_holes(v: Values) -> bool:
    return v.get("hole_pattern") not in (None, "none")


def _size_options(_: Values) -> list[tuple[str, str, bool]]:
    return [("M4", "M4", False), ("M5", "M5", False), ("M6", "M6", True), ("M8", "M8", False)]


def _hole_type_options(_: Values) -> list[tuple[str, str, bool]]:
    return [
        ("沉孔（内六角螺钉头埋入）", "counterbore", True),
        ("通孔（螺钉头露出）", "clearance", False),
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
]

PLATE_PARAMS = [p if p.name != "height_mm" else ParamSpec("thickness_mm", "厚度", required=True) for p in BLOCK_PARAMS]

FLANGE_PARAMS = [
    ParamSpec("outer_diameter_mm", "外径", required=True),
    ParamSpec("thickness_mm", "厚度", required=True),
    ParamSpec("bore_diameter_mm", "中心孔直径", required=True),
    *_hole_specs("bolt_circle", ("none", "bolt_circle", "match")),
    ParamSpec("bolt_circle_diameter_mm", "孔分布圆直径", required=_pcd_required, options=_pcd_options),
    ParamSpec("hub_diameter_mm", "凸台直径", default=0),
    ParamSpec("hub_height_mm", "凸台高度", default=0),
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
    "spacer": Family("spacer", "Tubular spacer", SPACER_PARAMS),
    "bracket": Family("bracket", "L bracket", BRACKET_PARAMS, "thickness_mm", ("base_holes", "upright_holes")),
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


def hole_count(family: str, v: Values) -> int:
    try:
        return sum(len(f) for f in hole_frames(family, v).values())
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return 0


def interfaces(family: str, v: Values) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if family in ("block", "plate", "flange"):
        top = part_height(family, v)
        total = top + float(v.get("hub_height_mm") or 0)
        out += [
            {"name": "bottom", "type": "plane", "value": 0.0, "rule": "z = 0, normal -Z"},
            {"name": "top", "type": "plane", "value": total, "rule": "normal +Z"},
        ]
        bore = v.get("bore_diameter_mm") or v.get("center_bore_diameter_mm")
        if bore:
            out.append({"name": "bore", "type": "hole", "value": float(bore), "rule": "center bore along Z"})
    elif family in ("shaft", "spacer"):
        out += [
            {"name": "axis", "type": "axis", "value": [0, 0, 1], "rule": "along +Z from z = 0"},
            {"name": "bottom", "type": "plane", "value": 0.0},
            {"name": "top", "type": "plane", "value": float(v.get("length_mm") or 0)},
        ]
        if family == "spacer":
            out.append({"name": "bore", "type": "hole", "value": float(v.get("inner_diameter_mm") or 0)})
    elif family == "bracket":
        out += [
            {"name": "bottom", "type": "plane", "value": 0.0},
            {"name": "upright_face", "type": "face", "rule": "outer face of the upright, x = 0"},
        ]
    for name in FAMILIES[family].hole_interfaces:
        frames = hole_frames(family, v).get(name) if all(v.get(p.name) is not None for p in FAMILIES[family].params if p.is_required(v)) else None
        if v.get("hole_pattern") == "match":
            out.append({"name": name, "type": "hole", "value": v.get("clearance_diameter_mm"), "rule": f"{v.get('hole_size')} holes located by the fasteners of the mated part"})
        elif frames:
            size = v.get("clearance_diameter_mm") or v.get("tap_drill_diameter_mm")
            rule = f"{len(frames)} x {v.get('hole_type')} for {v.get('hole_size')}"
            out.append({"name": name, "type": "thread" if v.get("hole_type") == "tapped" else "hole", "value": float(size) if size else None, "rule": rule})
    return out


def expected_bbox(family: str, v: Values) -> tuple[float, float, float]:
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
        return body

    frames = hole_frames(family, v)
    if family in ("block", "plate"):
        h = float(v["height_mm"] if family == "block" else v["thickness_mm"])
        body = Box(float(v["length_mm"]), float(v["width_mm"]), h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        bore = float(v.get("center_bore_diameter_mm") or 0)
        if bore:
            body -= Cylinder(bore / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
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


def catalog() -> list[dict[str, Any]]:
    """Family schemas for the lookup tool."""
    return [
        {
            "family": f.name,
            "title": f.title,
            "hole_interfaces": list(f.hole_interfaces),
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
