"""Geometry build: part generators, placement from mates, checks, and exports."""

from __future__ import annotations

import json
import math
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from build123d import (
    Align,
    Box,
    Compound,
    Cylinder,
    Location,
    Vector,
    export_gltf,
    export_step,
    export_stl,
)

from . import standards as S
from .analysis import analyze
from .bearings import STYLE as BEARING_STYLE, bearing_shape
from .families import FAMILIES, expected_bbox, generate, part_height
from .drawing import drawing_svg
from .metric import tap, threaded_rod
from .placement import Placed, place

DATA_DIR = Path(os.environ.get("FORGESPEC_GEOMETRY_DATA", Path(__file__).resolve().parent.parent / ".data"))
INTERFERENCE_TOL_MM3 = 0.01


@dataclass
class Job:
    job_id: str
    design: dict[str, Any]
    shapes: dict[str, Any]
    placed: list[Placed]
    notes: list[str] = field(default_factory=list)
    bbox: list[float] = field(default_factory=list)

    @property
    def dir(self) -> Path:
        return DATA_DIR / "jobs" / self.job_id


JOBS: dict[str, Job] = {}


def _values(part: dict[str, Any]) -> dict[str, Any]:
    return {p["name"]: p.get("value") for p in part.get("params", []) if p.get("value") is not None}


def _std_size_string(size: str) -> str:
    t = S.thread(size)
    return f"{size}-{S.fmt(t['pitch'])}"


def standard_shape(part: dict[str, Any]):
    ref = part["standard"]
    std = ref["standard"]
    v = _values(part)
    size = v.get("size")
    if std in ("ISO 4762", "ISO 4017"):
        from bd_warehouse.fastener import HexHeadScrew, SocketHeadCapScrew
        from build123d import Keep, Plane, split

        length = float(v["length_mm"])
        cls = SocketHeadCapScrew if std == "ISO 4762" else HexHeadScrew
        screw = cls(_std_size_string(size), length, std.replace("ISO ", "iso"), simple=True)
        shoulder = -screw.grip_length
        head = split(screw, bisect_by=Plane.XY.offset(shoulder), keep=Keep.TOP)
        return head + threaded_rod(screw.thread_diameter, screw.thread_pitch, -length, shoulder)
    if std == "GB/T 27":
        return reamed_bolt_shape(v)
    if std in S.COUNTERSUNK_STANDARDS:
        return countersunk_screw_shape(std, v)
    if S.table()["standards"][std]["family"] == "set_screw":
        return set_screw_shape(std, v)
    if std == "GB/T 117":
        return taper_pin_shape(v)
    if std == "ISO 4032":
        from bd_warehouse.fastener import HexNut

        from build123d import Solid

        nut = HexNut(_std_size_string(size), "iso4032", simple=True)
        blank = nut + Solid.make_cylinder(nut.thread_diameter / 2, nut.nut_thickness)
        return blank - tap(nut.thread_diameter, nut.thread_pitch, 0, nut.nut_thickness)
    if std == "ISO 7089":
        from bd_warehouse.fastener import PlainWasher

        return PlainWasher(size, "iso7089")
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    if std == "ISO 8734":
        return Cylinder(float(v["diameter_mm"]) / 2, float(v["length_mm"]), align=mn)
    if std in BEARING_STYLE:
        return bearing_shape(std, v)
    if std == "GB/T 3452.1":  # torus, sitting on z = 0
        from build123d import Torus

        d1, d2 = float(v["inner_diameter_mm"]), float(v["cross_section_mm"])
        return Location((0, 0, d2 / 2)) * Torus((d1 + d2) / 2, d2 / 2)
    if std == "GB/T 13871.1":
        return lip_seal_shape(v)
    if std == "DIN 471":
        h = float(v.get("width_mm") or v.get("thickness_mm"))
        return Cylinder(float(v["outer_diameter_mm"]) / 2, h, align=mn) - Cylinder(float(v["inner_diameter_mm"]) / 2, h, align=mn)
    if std == "DIN 6885":
        return Box(float(v["length_mm"]), float(v["width_mm"]), float(v["height_mm"]), align=mn)
    raise KeyError(f"no generator for {std}")


def lip_seal_shape(v: dict[str, Any]):
    """GB/T 13871.1 lip seal sitting on z = 0, lip toward +Z. Simplified, labelled: one revolved
    section (outer case a third of the wall, back web a quarter of b, a lip tapering to the shaft
    diameter d1); the garter spring and metal insert are not drawn."""
    from build123d import Axis, Polyline, make_face, revolve

    d1, D, b = float(v["inner_diameter_mm"]), float(v["outer_diameter_mm"]), float(v["width_mm"])
    ri, ro = d1 / 2, D / 2
    w = ro - ri
    pts = [(ro, 0.0), (ro, b), (ro - w / 3, b), (ro - w / 3, 0.25 * b), (ri + 0.3 * w, 0.25 * b),
           (ri + 0.1 * w, 0.85 * b), (ri, 0.85 * b), (ri, 0.65 * b), (ri + 0.2 * w, 0.0)]
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)


def reamed_bolt_shape(v: dict[str, Any]):
    """GB/T 27 bolt in the ISO 4017 layout of bd_warehouse (head above z = 0, corners on X, shank
    down to -l). Simplified, labelled: the handbook table gives no thread length, so the ds shank
    ends 1 mm short of the clamped length (the nut must clamp on thread) or, without a joint, at
    l - 1.5 d. The threaded end mates with ISO 4032."""
    from build123d import RegularPolygon, extrude

    s, k, ds, d, length = (float(v[n]) for n in ("width_across_flats_mm", "head_height_mm", "shank_diameter_mm", "thread_d_mm", "length_mm"))
    clamp = v.get("clamp_length_mm")
    shank = min(length, float(clamp) - 1 if clamp else length - 1.5 * d)
    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    head = extrude(RegularPolygon(s / math.sqrt(3), 6), k)
    return head + Cylinder(ds / 2, shank, align=mx) + threaded_rod(d, S.thread(v["size"])["pitch"], -length, -shank)


def _drive(v: dict[str, Any], top_d: float):
    """Slot n x t across the top face, or a hexagon socket s deep t (set screws print no t: depth s,
    simplified); both cut down from z = 0."""
    from build123d import RegularPolygon, extrude

    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    if v.get("slot_width_mm"):
        return Box(top_d + 1, float(v["slot_width_mm"]), float(v["slot_depth_mm"]), align=mx)
    s = float(v["socket_size_mm"])
    return Location((0, 0, -float(v.get("socket_depth_mm") or s))) * extrude(RegularPolygon(s / math.sqrt(3), 6), float(v.get("socket_depth_mm") or s))


def countersunk_screw_shape(std: str, v: dict[str, Any]):
    """GB/T 68 / GB/T 70.3 countersunk screw, head top at z = 0 and everything below it, so the head_seat
    at z = 0 sits flush with the countersunk face. The head is a rim of dk up to k - (dk - d) / 2 deep,
    then the 90 degree cone down to d; the nominal length includes the head. Simplified, labelled: the
    thread is a plain d cylinder."""
    from build123d import Cone

    d, dk, k, length = (float(v[n]) for n in ("thread_d_mm", "head_diameter_mm", "head_height_mm", "length_mm"))
    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    cone_h = (dk - d) / 2
    rim = max(k - cone_h, 0.0)
    cone = Cone(d / 2, dk / 2, cone_h, align=mx)  # bottom_radius is at -Z
    head = Cylinder(dk / 2, rim, align=mx) + Location((0, 0, -rim)) * cone if rim else cone
    body = head + Location((0, 0, -rim - cone_h)) * Cylinder(d / 2, length - rim - cone_h, align=mx)
    return body - _drive(v, dk)


def set_screw_shape(std: str, v: dict[str, Any]):
    """Slotted (GB/T 71/73/74/75) or hexagon socket (GB/T 77/78) set screw, top face at z = 0, length l
    down. Points from the table: cone to dt (71, 78), 45 degree chamfer to dp (73, 77), dog dp x z (75);
    the cup point (74) is a chamfer to dz, its recess not modelled (simplified, labelled)."""
    from build123d import Cone

    d, length, pd = float(v["thread_d_mm"]), float(v["length_mm"]), float(v["point_diameter_mm"])
    point = S.table()["standards"][std]["default_attributes"]["point"]
    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    tip = float(v["dog_length_mm"]) if point == "dog" else (d - pd) / 2
    body = Cylinder(d / 2, length - tip, align=mx)
    end = Location((0, 0, -(length - tip)))
    body += end * (Cylinder(pd / 2, tip, align=mx) if point == "dog" else Cone(pd / 2, d / 2, tip, align=mx))
    return body - _drive(v, d)


def taper_pin_shape(v: dict[str, Any]):
    """GB/T 117 taper pin, taper 1:50: small end d at z = 0, large end d + l / 50 at z = l. Simplified,
    labelled: the end radii a are not modelled."""
    from build123d import Cone

    d, length = float(v["diameter_mm"]), float(v["length_mm"])
    return Cone(d / 2, (d + length / 50) / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN))


def standard_expected_bbox(part: dict[str, Any]) -> tuple[float, float, float]:
    std = part["standard"]["standard"]
    v = _values(part)
    if std == "ISO 4762":
        return v["head_diameter_mm"], v["head_diameter_mm"], v["length_mm"] + v["head_height_mm"]
    if std == "ISO 4017":
        s = v["width_across_flats_mm"]
        return 2 * s / math.sqrt(3), s, v["length_mm"] + v["head_height_mm"]
    if std == "GB/T 27":
        s = v["width_across_flats_mm"]
        return 2 * s / math.sqrt(3), s, v["length_mm"] + v["head_height_mm"]
    if std in S.COUNTERSUNK_STANDARDS:
        return v["head_diameter_mm"], v["head_diameter_mm"], v["length_mm"]
    if S.table()["standards"][std]["family"] == "set_screw":
        return v["thread_d_mm"], v["thread_d_mm"], v["length_mm"]
    if std == "GB/T 117":
        big = v["diameter_mm"] + v["length_mm"] / 50
        return big, big, v["length_mm"]
    if std == "ISO 4032":
        s = v["width_across_flats_mm"]
        return 2 * s / math.sqrt(3), s, v["thickness_mm"]
    if std in ("ISO 7089", "DIN 471"):
        return v["outer_diameter_mm"], v["outer_diameter_mm"], v["thickness_mm"]
    if std == "ISO 8734":
        return v["diameter_mm"], v["diameter_mm"], v["length_mm"]
    if std == "GB/T 13871.1":
        return v["outer_diameter_mm"], v["outer_diameter_mm"], v["width_mm"]
    if std == "GB/T 3452.1":
        od = v["inner_diameter_mm"] + 2 * v["cross_section_mm"]
        return od, od, v["cross_section_mm"]
    if std in BEARING_STYLE:
        return v["outer_diameter_mm"], v["outer_diameter_mm"], v["width_mm"]
    if std == "DIN 6885":
        return v["length_mm"], v["width_mm"], v["height_mm"]
    raise KeyError(std)


def part_shape(part: dict[str, Any]):
    if part["kind"] == "standard":
        return standard_shape(part)
    return generate(part["family"], _values(part))


def part_label(part: dict[str, Any]) -> str:
    if part["kind"] == "standard":
        ref = part["standard"]
        return f"{ref['standard']} {ref['designation']}"
    return part["name"]


def step_name(part: dict[str, Any]) -> str:
    """STEP product name. OCCT writes names as raw bytes, so keep them ASCII: standard parts use the
    designation, custom parts their id and family. Copies of one part share one STEP product."""
    if part["kind"] == "standard":
        return part_label(part)
    name = part["name"] if part["name"].isascii() else part["id"]
    return f"{name} ({part['family']})"


def _cut_match_holes(design, shapes, placed) -> None:
    """Parts with hole_pattern 'match' get clearance holes where the placed screws pass through them."""
    parts = {p["id"]: p for p in design["parts"]}
    inst = {i["id"]: i for i in design["assembly"]["instances"]}
    for pid, part in parts.items():
        v = _values(part)
        if part["kind"] != "custom" or v.get("hole_pattern") != "match" or not v.get("clearance_diameter_mm"):
            continue
        linked = set()
        for m in design["assembly"]["mates"]:
            if m["type"] != "fastened":
                continue
            for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
                if inst[other["instanceId"]]["partId"] == pid and parts[inst[end["instanceId"]]["partId"]]["kind"] == "standard":
                    linked.add(end["instanceId"])
        host = next((p for p in placed if p.part_id == pid), None)
        if host is None:
            continue
        body = shapes[pid]
        r = float(v["clearance_diameter_mm"]) / 2
        size = body.bounding_box().size
        span = 3 * max(size.X, size.Y, size.Z)
        for p in placed:
            if p.instance_id in linked and S.table()["standards"][parts[p.part_id]["standard"]["standard"]]["kind"] == "screw":
                local = host.loc.inverse() * p.loc
                body = body - local * Cylinder(r, span, align=(Align.CENTER, Align.CENTER, Align.CENTER))
        shapes[pid] = body
        for p in placed:
            if p.part_id == pid:
                p.shape = body.moved(p.loc)


def build(design_in: dict[str, Any], job_id: str | None = None) -> dict[str, Any]:
    result = analyze(design_in)
    if not result["ready"]:
        return {"ok": False, "gaps": [g for g in result["gaps"] if g["required"]], "errors": result["errors"]}
    design = result.get("flat") or result["design"]
    groups = result.get("groups") or {}
    for i in design["assembly"]["instances"]:
        if groups.get(i["id"]):
            i["group"] = groups[i["id"]]
    job_id = job_id or uuid.uuid4().hex[:12]
    shapes: dict[str, Any] = {}
    for part in design["parts"]:
        shape = part_shape(part)
        if not shape:
            return {"ok": False, "gaps": [], "errors": [f"{part['id']} ({part['family']}): no solid generated with the supplied dimensions."]}
        shapes[part["id"]] = shape
    placed, notes = place(design, shapes)
    _cut_match_holes(design, shapes, placed)
    job = Job(job_id, design, shapes, placed, notes)
    job.dir.mkdir(parents=True, exist_ok=True)
    parts = {p["id"]: p for p in design["parts"]}

    nodes = []
    step_nodes = []
    for p in placed:
        s = p.shape.moved(Location())
        s.label = p.node
        nodes.append(s)
        t = shapes[p.part_id].moved(p.loc)
        t.label = step_name(parts[p.part_id])
        step_nodes.append(t)
    asm_id = design["assembly"].get("id", "asm")
    asm = Compound(children=nodes, label=asm_id)
    bb = asm.bounding_box()
    job.bbox = [round(bb.size.X, 3), round(bb.size.Y, 3), round(bb.size.Z, 3)]
    # export_gltf already converts Z-up CAD coordinates to Y-up glTF with a root rotation.
    export_gltf(Compound(children=nodes, label=asm_id), str(job.dir / "model.glb"), binary=True, linear_deflection=0.01, angular_deflection=0.2)
    export_step(Compound(children=step_nodes, label=asm_id), str(job.dir / "model.step"))
    export_stl(asm, str(job.dir / "model.stl"), tolerance=0.01, angular_tolerance=0.2)
    try:
        svg = drawing_svg(job)
        (job.dir / "drawing.svg").write_text(svg, encoding="utf-8")
        import resvg_py

        # raster copy for the vision review
        (job.dir / "drawing.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=1800, dpi=96.0, background="#ffffff")))
    except Exception as err:  # noqa: BLE001 - fallback: a failed drawing must not fail the build; reported in notes
        notes.append(f"2D drawing not generated: {err}")
    (job.dir / "design.json").write_text(json.dumps(design, ensure_ascii=False, indent=1), encoding="utf-8")
    JOBS[job_id] = job
    report = _report(job, checks=None)
    return {"ok": True, "jobId": job_id, "bboxMm": job.bbox, "files": _files(), "bom": report["bom"], "notes": notes, "design": result["design"]}


def _files() -> dict[str, str]:
    return {"glb": "model.glb", "step": "model.step", "stl": "model.stl", "report": "report.json", "drawing": "drawing.svg", "drawing_png": "drawing.png"}


def bom(design: dict[str, Any]) -> list[dict[str, Any]]:
    parts = {p["id"]: p for p in design["parts"]}
    rows: dict[str, dict[str, Any]] = {}
    for i in design["assembly"]["instances"]:
        p = parts[i["partId"]]
        row = rows.setdefault(p["id"], {"partId": p["id"], "name": p["name"], "kind": p["kind"], "family": p["family"],
                                        "designation": part_label(p), "material": p.get("material"), "qty": 0, "instances": []})
        row["qty"] += i["qty"]
        if p.get('material') == 'HT250':
            from . import library

            row['materialProperties'] = library.get('Grey iron', p['material'])
        row["instances"].append(i["id"])
        if i.get("group"):
            row.setdefault("groups", [])
            if i["group"] not in row["groups"]:
                row["groups"].append(i["group"])
    return list(rows.values())


def _report(job: Job, checks: list[dict[str, Any]] | None) -> dict[str, Any]:
    report = {
        "jobId": job.job_id,
        "design": job.design,
        "bom": bom(job.design),
        "dimensions": [{"partId": p["id"], "name": v["name"], "value": v.get("value"), "unit": v.get("unit"),
                        "source": v.get("source"), "evidence": v.get("evidence", []),
                        "measurement": v.get("measurement"), "uncertaintyMm": (v.get("measurement") or {}).get("uncertaintyMm")}
                       for p in job.design["parts"] for v in p.get("params", [])],
        "bboxMm": job.bbox,
        "nodes": [{"node": p.node, "instanceId": p.instance_id, "partId": p.part_id,
                   "positionMm": [round(c, 3) for c in tuple(p.loc.position)]} for p in job.placed],
        "notes": job.notes,
        "units": {"step": "mm, Z-up", "stl": "mm, Z-up", "glb": "m, Y-up (glTF)"},
        "checks": checks,
    }
    if any((p.get("standard") or {}).get("standard") in (*S.SCREW_STANDARDS, "ISO 4032") for p in job.design["parts"]):
        report["threadAssumptions"] = "Right-hand metric threads, flat roots, 45° entries and 0.04P radial tap allowance; thread tolerances not checked."
    (job.dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def load_job(job_id: str) -> Job | None:
    if job_id in JOBS:
        return JOBS[job_id]
    path = DATA_DIR / "jobs" / job_id / "design.json"
    if not path.exists():
        return None
    out = build(json.loads(path.read_text(encoding="utf-8")), job_id)
    return JOBS.get(job_id) if out.get("ok") else None


def check(job_id: str) -> list[dict[str, Any]] | None:
    from .checks import run_checks

    job = load_job(job_id)
    if job is None:
        return None
    checks = run_checks(job)
    _report(job, checks)
    return checks


def job_file(job_id: str, name: str) -> Path | None:
    if name not in _files().values() or not all(c.isalnum() or c in "-_" for c in job_id):
        return None
    path = DATA_DIR / "jobs" / job_id / name
    return path if path.exists() else None


__all__ = ["build", "check", "job_file", "place", "part_height", "FAMILIES", "expected_bbox", "standard_expected_bbox"]
