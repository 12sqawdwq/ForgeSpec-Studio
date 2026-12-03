"""Observations of a built job for the shared acceptance gate. Expected values never reach this module;
each probe names a requirement and what to measure, and the verdict is computed by the reviewer's manifest."""

import json
from typing import Any

from .build import load_job

AXES = {"x": 0, "y": 1, "z": 2}


def _matches(part: dict[str, Any], selector: dict[str, Any]) -> bool:
    standard = part.get("standard")
    standard = standard.get("standard") if isinstance(standard, dict) else standard
    return bool(selector) and all(
        (key == "family" and part.get("family") == value) or (key == "standard" and standard == value)
        or (key == "kind" and part.get("kind") == value)
        for key, value in selector.items())


def _measure(job, probe: dict[str, Any], checks: list[dict[str, Any]] | None) -> dict[str, Any]:
    m = probe.get("measure") or {}
    kind = m.get("kind")
    parts = {p["id"]: p for p in job.design["parts"]}

    def nodes(selector):
        found = [p for p in job.placed if _matches(parts[p.part_id], selector or {})]
        return found, [job.shapes[p.part_id].moved(p.loc).bounding_box() for p in found]

    def one(selector, what):
        found, boxes = nodes(selector)
        if len(found) != 1:
            raise LookupError(f"{what}: expected one placed solid matching {selector}, found {len(found)}")
        return found[0], boxes[0]

    src = f"{job.job_id}"
    if kind == "count":
        found, _ = nodes(m.get("part"))
        return dict(observed=len(found), unit="count", source=f"{src} placed nodes matching {m.get('part')}")
    if kind in ("extent", "edgeDistance"):
        axis = AXES[m["axis"]]
        if kind == "extent":
            node, box = one(m.get("part"), "extent")
            return dict(observed=round(tuple(box.size)[axis], 3), unit="mm", source=f"{src} {node.node} placed solid extent along {m['axis']}")
        _, base = one(m.get("from"), "edgeDistance base")
        found, _ = nodes(m.get("part"))
        found = sorted(found, key=lambda p: tuple(round(c, 3) for c in p.loc.position))
        index = int(m.get("index", 0))
        if not 1 <= index <= len(found):
            raise LookupError(f"edgeDistance: instance {index} of {len(found)} placed solids matching {m.get('part')}")
        node = found[index - 1]
        c = tuple(node.loc.position)[axis]
        low, high = tuple(base.min)[axis], tuple(base.max)[axis]
        return dict(observed=round(min(c - low, high - c), 3), unit="mm",
                    source=f"{src} {node.node} axis to nearest {m['axis']} face of the placed base solid")
    if kind == "check":
        if checks is None:
            raise LookupError("checks have not run for this job")
        if m.get("id"):
            hits = [c for c in checks if c["id"] == m["id"]]
        else:
            ids = {pid for pid, p in parts.items() if _matches(p, m.get("part") or {})}
            hits = [c for c in checks if c["id"].endswith(m.get("suffix", "\0")) and c.get("partId") in ids]
        statuses = {c["status"] for c in hits}
        if not hits or not statuses <= {"pass", "fail"}:
            raise LookupError(f"no pass/fail check for {m}")
        return dict(observed="fail" if "fail" in statuses else "pass", unit="status",
                    source=f"{src} checks {', '.join(c['id'] for c in hits)}")
    raise LookupError(f"unknown measure {kind!r}")


def measure(job_id: str, probes: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    job = load_job(job_id)
    if job is None:
        return None
    report = job.dir / "report.json"
    checks = json.loads(report.read_text(encoding="utf-8")).get("checks") if report.exists() else None
    out = []
    for probe in probes:
        rid = str(probe.get("requirementId"))
        try:
            out.append(dict(requirementId=rid, **_measure(job, probe, checks)))
        except (LookupError, KeyError, ValueError, TypeError) as err:
            # Fallback: an unmeasurable probe is reported as missing evidence, never as a value.
            out.append(dict(requirementId=rid, missing=str(err)))
    return out
