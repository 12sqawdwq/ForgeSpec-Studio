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
    Plane,
    Vector,
    export_gltf,
    export_step,
    export_stl,
)

from . import standards as S
from .analysis import analyze
from .families import FAMILIES, expected_bbox, generate, hole_frames, part_height

DATA_DIR = Path(os.environ.get("FORGESPEC_GEOMETRY_DATA", Path(__file__).resolve().parent.parent / ".data"))
INTERFERENCE_TOL_MM3 = 0.01
LAYOUT_GAP_MM = 20.0


@dataclass
class Placed:
    node: str  # GLB node name: "<instanceId>" or "<instanceId>#<n>"
    instance_id: str
    part_id: str
    copy: int
    loc: Location
    shape: Any = None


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
    if std == "ISO 4762":
        from bd_warehouse.fastener import SocketHeadCapScrew

        return SocketHeadCapScrew(_std_size_string(size), float(v["length_mm"]), "iso4762", simple=True)
    if std == "ISO 4017":
        from bd_warehouse.fastener import HexHeadScrew

        return HexHeadScrew(_std_size_string(size), float(v["length_mm"]), "iso4017", simple=True)
    if std == "ISO 4032":
        from bd_warehouse.fastener import HexNut

        return HexNut(_std_size_string(size), "iso4032", simple=True)
    if std == "ISO 7089":
        from bd_warehouse.fastener import PlainWasher

        return PlainWasher(size, "iso7089")
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    if std == "ISO 8734":
        return Cylinder(float(v["diameter_mm"]) / 2, float(v["length_mm"]), align=mn)
    if std in ("ISO 15", "DIN 471"):
        h = float(v.get("width_mm") or v.get("thickness_mm"))
        return Cylinder(float(v["outer_diameter_mm"]) / 2, h, align=mn) - Cylinder(float(v["inner_diameter_mm"]) / 2, h, align=mn)
    if std == "DIN 6885":
        return Box(float(v["length_mm"]), float(v["width_mm"]), float(v["height_mm"]), align=mn)
    raise KeyError(f"no generator for {std}")


def standard_expected_bbox(part: dict[str, Any]) -> tuple[float, float, float]:
    std = part["standard"]["standard"]
    v = _values(part)
    if std == "ISO 4762":
        return v["head_diameter_mm"], v["head_diameter_mm"], v["length_mm"] + v["head_height_mm"]
    if std == "ISO 4017":
        s = v["width_across_flats_mm"]
        return 2 * s / math.sqrt(3), s, v["length_mm"] + v["head_height_mm"]
    if std == "ISO 4032":
        s = v["width_across_flats_mm"]
        return 2 * s / math.sqrt(3), s, v["thickness_mm"]
    if std in ("ISO 7089", "DIN 471"):
        return v["outer_diameter_mm"], v["outer_diameter_mm"], v["thickness_mm"]
    if std == "ISO 8734":
        return v["diameter_mm"], v["diameter_mm"], v["length_mm"]
    if std == "ISO 15":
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


def _vec(t) -> Vector:
    return Vector(*t)


def place(design: dict[str, Any], shapes: dict[str, Any]) -> tuple[list[Placed], list[str]]:
    """Locate every instance copy from the mates; unconnected copies are laid out along +X."""
    parts = {p["id"]: p for p in design["parts"]}
    instances = design["assembly"]["instances"]
    inst = {i["id"]: i for i in instances}
    locs: dict[tuple[str, int], Location] = {}
    notes: list[str] = []

    def node(iid: str, k: int) -> str:
        return iid if inst[iid]["qty"] == 1 else f"{iid}#{k + 1}"

    root = next((i for i in instances if parts[i["partId"]]["kind"] == "custom"), instances[0])
    locs[(root["id"], 0)] = Location()

    def kind_of(iid: str) -> str | None:
        p = parts[inst[iid]["partId"]]
        if p["kind"] != "standard":
            return None
        return S.table()["standards"][p["standard"]["standard"]]["kind"]

    def z_extent(pid: str) -> tuple[float, float]:
        bb = shapes[pid].bounding_box()
        return bb.min.Z, bb.max.Z

    progress = True
    while progress:
        progress = False
        for mate in design["assembly"]["mates"]:
            a, b = mate["a"], mate["b"]
            if mate["type"] == "fastened":
                fast, hole = (a, b) if kind_of(a["instanceId"]) else (b, a)
                f_iid, h_iid = fast["instanceId"], hole["instanceId"]
                hp = parts[inst[h_iid]["partId"]]
                if hp["kind"] != "custom" or (f_iid, 0) in locs:
                    continue
                if not any((h_iid, k) in locs for k in range(inst[h_iid]["qty"])):
                    continue
                hv = _values(hp)
                frames = hole_frames(hp["family"], hv).get(hole["interface"], [])
                if not frames:
                    continue
                fkind = kind_of(f_iid)
                if fkind in ("nut", "washer"):
                    continue  # placed on the axis of the screw that shares the hole, below
                for k in range(inst[f_iid]["qty"]):
                    hk = min(k // len(frames), inst[h_iid]["qty"] - 1)
                    base = locs.get((h_iid, hk))
                    if base is None:
                        continue
                    fr = frames[k % len(frames)]
                    entry, d = _vec(fr.pos), _vec(fr.dir)
                    drop = float(hv.get("counterbore_depth_mm") or 0) if hv.get("hole_type") == "counterbore" and fr.dir == (0, 0, -1) else 0.0
                    locs[(f_iid, k)] = base * Location(Plane(origin=entry + d * drop, z_dir=-d))
                progress = True
            else:
                ends = [(a, (a["instanceId"], 0) in locs), (b, (b["instanceId"], 0) in locs)]
                if ends[0][1] == ends[1][1]:
                    continue
                placed_end = ends[0][0] if ends[0][1] else ends[1][0]
                free_end = ends[1][0] if ends[0][1] else ends[0][0]
                p_pid = inst[placed_end["instanceId"]]["partId"]
                u_pid = inst[free_end["instanceId"]]["partId"]
                base = locs[(placed_end["instanceId"], 0)]
                pz0, pz1 = z_extent(p_pid)
                uz0, uz1 = z_extent(u_pid)
                if mate["type"] == "coaxial":
                    offset = Vector(0, 0, (pz0 + pz1) / 2 - (uz0 + uz1) / 2)
                    pp = parts[p_pid]
                    if pp["kind"] == "custom" and placed_end["interface"].endswith("holes"):
                        frames = hole_frames(pp["family"], _values(pp)).get(placed_end["interface"], [])
                        if frames:
                            offset += Vector(frames[0].pos[0], frames[0].pos[1], 0)
                    locs[(free_end["instanceId"], 0)] = base * Location(offset)
                else:
                    p_plane = pz1 if placed_end["interface"] != "bottom" else pz0
                    u_plane = uz0 if p_plane == pz1 else uz1
                    locs[(free_end["instanceId"], 0)] = base * Location((0, 0, p_plane - u_plane))
                progress = True

    _place_nuts(design, parts, inst, locs, kind_of)

    placed: list[Placed] = []
    cursor = None
    for i in instances:
        for k in range(i["qty"]):
            if (i["id"], k) not in locs:
                continue
            placed.append(Placed(node(i["id"], k), i["id"], i["partId"], k, locs[(i["id"], k)]))
    if placed:
        cursor = max(shapes[p.part_id].moved(p.loc).bounding_box().max.X for p in placed)
    for i in instances:
        for k in range(i["qty"]):
            if (i["id"], k) in locs:
                continue
            bb = shapes[i["partId"]].bounding_box()
            x = (cursor if cursor is not None else bb.min.X) + LAYOUT_GAP_MM - bb.min.X
            loc = Location((x, 0, 0))
            cursor = x + bb.max.X
            placed.append(Placed(node(i["id"], k), i["id"], i["partId"], k, loc))
            notes.append(f"{node(i['id'], k)} has no locating mate; laid out along +X")
    for p in placed:
        p.shape = shapes[p.part_id].moved(p.loc)
    placed.sort(key=lambda p: [x["id"] for x in instances].index(p.instance_id) * 1000 + p.copy)
    return placed, notes


def _place_nuts(design, parts, inst, locs, kind_of) -> None:
    """Washers then a nut go on each screw's axis, below the clamped stack (through-bolt joints)."""
    mates = [m for m in design["assembly"]["mates"] if m["type"] == "fastened"]

    def holes_of(iid: str) -> set[str]:
        out = set()
        for m in mates:
            for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
                if end["instanceId"] == iid and parts[inst[other["instanceId"]]["partId"]]["kind"] == "custom":
                    out.add(other["instanceId"])
        return out

    screws = [iid for iid in inst if kind_of(iid) == "screw" and (iid, 0) in locs]
    for kind in ("washer", "nut"):
        for iid in inst:
            if kind_of(iid) != kind or (iid, 0) in locs:
                continue
            screw = next((s for s in screws if holes_of(s) & holes_of(iid)), None)
            if not screw:
                continue
            sv = _values(parts[inst[screw]["partId"]])
            offset = float(sv.get("clamp_length_mm") or 0)
            for w in inst:
                if kind == "nut" and kind_of(w) == "washer" and holes_of(w) & holes_of(iid):
                    offset += float(_values(parts[inst[w]["partId"]]).get("thickness_mm") or 0)
            for k in range(inst[iid]["qty"]):
                base = locs.get((screw, k))
                if base is not None:
                    # screw local -Z runs down the shank; flip so the nut/washer stacks along it
                    locs[(iid, k)] = base * Location((0, 0, -offset)) * Location((0, 0, 0), (1, 0, 0), 180)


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
    design = result["design"]
    job_id = job_id or uuid.uuid4().hex[:12]
    shapes: dict[str, Any] = {}
    for part in design["parts"]:
        shapes[part["id"]] = part_shape(part)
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
    (job.dir / "design.json").write_text(json.dumps(design, ensure_ascii=False, indent=1), encoding="utf-8")
    JOBS[job_id] = job
    report = _report(job, checks=None)
    return {"ok": True, "jobId": job_id, "bboxMm": job.bbox, "files": _files(), "bom": report["bom"], "notes": notes, "design": design}


def _files() -> dict[str, str]:
    return {"glb": "model.glb", "step": "model.step", "stl": "model.stl", "report": "report.json"}


def bom(design: dict[str, Any]) -> list[dict[str, Any]]:
    parts = {p["id"]: p for p in design["parts"]}
    rows: dict[str, dict[str, Any]] = {}
    for i in design["assembly"]["instances"]:
        p = parts[i["partId"]]
        row = rows.setdefault(p["id"], {"partId": p["id"], "name": p["name"], "kind": p["kind"], "family": p["family"],
                                        "designation": part_label(p), "material": p.get("material"), "qty": 0, "instances": []})
        row["qty"] += i["qty"]
        row["instances"].append(i["id"])
    return list(rows.values())


def _report(job: Job, checks: list[dict[str, Any]] | None) -> dict[str, Any]:
    report = {
        "jobId": job.job_id,
        "design": job.design,
        "bom": bom(job.design),
        "bboxMm": job.bbox,
        "nodes": [{"node": p.node, "instanceId": p.instance_id, "partId": p.part_id,
                   "positionMm": [round(c, 3) for c in tuple(p.loc.position)]} for p in job.placed],
        "notes": job.notes,
        "units": {"step": "mm, Z-up", "stl": "mm, Z-up", "glb": "m, Y-up (glTF)"},
        "checks": checks,
    }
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
