"""Part and assembly self-checks on a built job."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from . import standards as S
from .families import expected_bbox, hole_frames

INTERFERENCE_TOL_MM3 = 0.01


def _check(cid: str, scope: str, status: str, message: str, part_id: str | None = None) -> dict[str, Any]:
    out = {"id": cid, "scope": scope, "status": status, "message": message}
    if part_id:
        out["partId"] = part_id
    return out


def _values(part: dict[str, Any]) -> dict[str, Any]:
    return {p["name"]: p.get("value") for p in part.get("params", []) if p.get("value") is not None}


def run_checks(job) -> list[dict[str, Any]]:
    from .build import bom, standard_expected_bbox

    design = job.design
    parts = {p["id"]: p for p in design["parts"]}
    inst = {i["id"]: i for i in design["assembly"]["instances"]}
    out: list[dict[str, Any]] = []

    for pid, part in parts.items():
        shape = job.shapes[pid]
        valid = shape.is_valid and shape.volume > 0
        out.append(_check(f"{pid}:brep", "part", "pass" if valid else "fail",
                          f"BRep {'valid' if valid else 'INVALID'}, volume {shape.volume:.1f} mm³", pid))
        bb = shape.bounding_box().size
        actual = sorted([bb.X, bb.Y, bb.Z])
        if part["kind"] == "standard":
            expected = sorted(float(x) for x in standard_expected_bbox(part))
            tol = [max(0.6, 0.03 * e) for e in expected]  # bd_warehouse models max-material heads
        else:
            expected = sorted(float(x) for x in expected_bbox(part["family"], _values(part)))
            tol = [0.01] * 3
        diffs = [abs(a - e) for a, e in zip(actual, expected)]
        ok = all(d <= t for d, t in zip(diffs, tol))
        fmt = lambda xs: " x ".join(f"{x:.2f}" for x in xs)  # noqa: E731 - local formatter
        out.append(_check(f"{pid}:bbox", "part", "pass" if ok else "fail",
                          f"bbox {fmt(actual)} vs params {fmt(expected)}", pid))

    # Interference between placed copies; screws in tapped holes are expected to overlap.
    tapped_pairs = set()
    links = []
    for mate in design["assembly"]["mates"]:
        if mate["type"] != "fastened":
            continue
        a, b = mate["a"], mate["b"]
        pa, pb = parts[inst[a["instanceId"]]["partId"]], parts[inst[b["instanceId"]]["partId"]]
        fast, hole = ((a, pa), (b, pb)) if pa["kind"] == "standard" else ((b, pb), (a, pa))
        if hole[1]["kind"] == "custom":
            links.append((mate, fast, hole))
            if _values(hole[1]).get("hole_type") == "tapped":
                tapped_pairs.add(frozenset((fast[0]["instanceId"], hole[0]["instanceId"])))
    clashes = []
    for p, q in combinations(job.placed, 2):
        if frozenset((p.instance_id, q.instance_id)) in tapped_pairs:
            continue
        b1, b2 = p.shape.bounding_box(), q.shape.bounding_box()
        if b1.min.X > b2.max.X or b2.min.X > b1.max.X or b1.min.Y > b2.max.Y or b2.min.Y > b1.max.Y or b1.min.Z > b2.max.Z or b2.min.Z > b1.max.Z:
            continue
        common = p.shape.intersect(q.shape)
        if common is None:
            vol = 0.0
        elif isinstance(common, list):
            vol = sum(getattr(c, "volume", 0.0) for c in common)
        else:
            vol = common.volume
        if vol > INTERFERENCE_TOL_MM3:
            clashes.append(f"{p.node} ∩ {q.node} = {vol:.2f} mm³")
    out.append(_check("assembly:interference", "assembly", "fail" if clashes else "pass",
                      "; ".join(clashes) if clashes else f"no interference between {len(job.placed)} placed bodies"))

    seen_length: set[str] = set()
    for mate, (fend, fpart), (hend, hpart) in links:
        fv, hv = _values(fpart), _values(hpart)
        kind = S.table()["standards"][fpart["standard"]["standard"]]["kind"]
        if kind != "screw":
            continue
        size = fv.get("size")
        d = fv.get("thread_d_mm")
        mid = mate["id"]
        problems = []
        if hv.get("hole_size") != size:
            problems.append(f"hole size {hv.get('hole_size')} != screw {size}")
        if hv.get("hole_type") in ("clearance", "counterbore"):
            clr = hv.get("clearance_diameter_mm")
            iso = S.clearance_hole(size)
            if clr is None or clr <= d:
                problems.append(f"clearance Ø{clr} does not clear d={d}")
            elif iso and abs(clr - iso) > 1e-6:
                problems.append(f"clearance Ø{S.fmt(clr)} differs from ISO 273 medium Ø{S.fmt(iso)}")
        if hv.get("hole_type") == "counterbore":
            cb_d, cb_h = hv.get("counterbore_diameter_mm"), hv.get("counterbore_depth_mm")
            hd, hh = fv.get("head_diameter_mm"), fv.get("head_height_mm")
            if hd is None or cb_d is None or cb_d < hd + 0.5:
                problems.append(f"counterbore Ø{cb_d} too small for head Ø{hd}")
            if hh is None or cb_h is None or cb_h < hh:
                problems.append(f"counterbore depth {cb_h} < head height {hh}")
        msg = (f"{size} screw ↔ {hpart['name']} holes: clearance Ø{S.fmt(hv.get('clearance_diameter_mm') or 0)}"
               + (f", counterbore Ø{S.fmt(hv['counterbore_diameter_mm'])} x {S.fmt(hv['counterbore_depth_mm'])}" if hv.get("hole_type") == "counterbore" else ""))
        out.append(_check(f"{mid}:fit", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, fpart["id"]))

        if hv.get("hole_type") != "tapped" and fv.get("min_length_mm") is not None and mid not in seen_length:
            seen_length.add(mid)
            for m2, e1, _ in links:
                if e1[0]["instanceId"] == fend["instanceId"]:
                    seen_length.add(m2["id"])
            length, clamp, need = float(fv["length_mm"]), float(fv["clamp_length_mm"]), float(fv["min_length_mm"])
            rule = next((p.get("rule") for p in fpart["params"] if p["name"] == "min_length_mm"), "")
            out.append(_check(f"{mid}:length", "assembly", "pass" if length >= need - 1e-6 else "fail",
                              f"{fpart['standard']['designation']}: length {S.fmt(length)} mm >= required {S.fmt(need)} mm ({rule})"
                              if length >= need - 1e-6 else f"{fpart['standard']['designation']} too short: {S.fmt(length)} < {S.fmt(need)} mm ({rule})", fpart["id"]))
        if hv.get("hole_pattern") != "match":
            frames = hole_frames(hpart["family"], hv).get(hend["interface"], [])
            expected = len(frames) * sum(i["qty"] for i in inst.values() if i["partId"] == hpart["id"])
            qty = inst[fend["instanceId"]]["qty"]
            out.append(_check(f"{mid}:count", "assembly", "pass" if qty == expected else "fail",
                              f"{qty} screws for {expected} holes in {hpart['name']}.{hend['interface']}", fpart["id"]))

    rows = bom(design)
    nodes = len(job.placed)
    total = sum(r["qty"] for r in rows)
    bom_ok = nodes == total and all(r["partId"] in parts for r in rows)
    out.append(_check("assembly:bom", "assembly", "pass" if bom_ok else "fail",
                      f"BOM {len(rows)} lines / {total} pcs; {nodes} bodies placed: "
                      + ", ".join(f"{r['designation']} x{r['qty']}" for r in rows)))
    for note in job.notes:
        out.append(_check(f"assembly:layout:{len(out)}", "assembly", "warn", note))
    return out
