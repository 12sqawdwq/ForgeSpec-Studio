"""Functional check: turn each rotor joint through a revolution and look for collisions.

A rotor joint is a revolute mate whose moving part is a crankshaft, camshaft or bladed disk.
Placement is re-run with the joint angle advanced; every body whose location changes moves with
the joint. Pistons are not rigid with the crank: each piston stays on the line its pin had at
the start (its bore axis) at connecting-rod length from the moved big end, and its rod turns to
join the two, which is the slider-crank solution. Bodies mated to a piston other than its rod
(the piston pin) follow the piston.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from build123d import Location, Vector

from .placement import Placed, place, values

ROTORS = ("crankshaft", "camshaft", "blade_disk")
STEPS = 8
TOL_MM3 = 0.01


def _family(design, iid: str) -> str:
    parts = {p["id"]: p for p in design["parts"]}
    inst = {i["id"]: i for i in design["assembly"]["instances"]}
    return parts[inst[iid]["partId"]].get("family", "")


def rotor_joints(design: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for m in design["assembly"]["mates"]:
        if m["type"] == "revolute" and any(_family(design, e["instanceId"]) in ROTORS for e in (m["a"], m["b"])):
            ends = [e["instanceId"] for e in (m["a"], m["b"])]
            # a crank pin -> rod joint is driven by the crank, not a rotor of its own
            if not any(_family(design, i) == "connecting_rod" for i in ends):
                out.append(m)
    return out


def _key(p: Placed) -> tuple[str, int]:
    return p.instance_id, p.copy


def _same(a: Location, b: Location) -> bool:
    pa, pb = Vector(*a.position), Vector(*b.position)
    oa, ob = Vector(*a.orientation), Vector(*b.orientation)
    return (pa - pb).length < 1e-6 and (oa - ob).length < 1e-6


def _pt(loc: Location, x: float) -> Vector:
    """World position of the local point (x, 0, 0)."""
    return Vector(*(loc * Location((x, 0, 0))).position)


def _slider_crank(design, base: dict, moved: dict) -> None:
    """Put pistons back on their bore axes and swing their rods (in place in `moved`)."""
    parts = {p["id"]: p for p in design["parts"]}
    inst = {i["id"]: i for i in design["assembly"]["instances"]}
    fam = {iid: parts[i["partId"]].get("family", "") for iid, i in inst.items()}
    for m in design["assembly"]["mates"]:
        ends = {fam[e["instanceId"]]: e["instanceId"] for e in (m["a"], m["b"])}
        rod, piston = ends.get("connecting_rod"), ends.get("piston")
        if not rod or not piston:
            continue
        c = float(values(parts[inst[rod]["partId"]])["center_distance_mm"])
        # bodies on the piston, or on the rod's small end (a piston pin mated to either), follow the piston
        followers = {o["instanceId"] for mm in design["assembly"]["mates"] for e, o in ((mm["a"], mm["b"]), (mm["b"], mm["a"]))
                     if (e["instanceId"] == piston or (e["instanceId"] == rod and e["interface"] == "small_end"))
                     and o["instanceId"] not in (rod, piston) and fam[o["instanceId"]] != "connecting_rod" and (o["instanceId"], 0) in moved}
        for k in range(inst[piston]["qty"]):
            rk = (rod, k % inst[rod]["qty"])
            if rk not in moved or _same(base[rk], moved[rk]):
                continue
            b0, pin0 = _pt(base[rk], 0), _pt(base[rk], c)
            b1, rigid = _pt(moved[rk], 0), _pt(moved[rk], c)
            u = (pin0 - b0).normalized()
            # pin = pin0 + t u with |pin - b1| = c: the root nearest the start position
            w = pin0 - b1
            bq, cq = 2 * u.dot(w), w.dot(w) - c * c
            disc = bq * bq - 4 * cq
            if disc < 0:
                continue  # stroke longer than the rod allows; the rigid pose stays and the check reports it
            t = min((-bq + math.sqrt(disc)) / 2, (-bq - math.sqrt(disc)) / 2, key=abs)
            pin = pin0 + u * t
            a, b = (rigid - b1).normalized(), (pin - b1).normalized()
            # the rod turns about its big-end axis (parallel to the crank axis); a signed angle
            # also handles the half turn where a and b are antiparallel
            z = (Vector(*(moved[rk] * Location((0, 0, 1))).position) - b1).normalized()
            ang = math.degrees(math.atan2(z.dot(a.cross(b)), a.dot(b)))
            if abs(ang) > 1e-9:
                rot = Location(tuple(b1)) * Location((0, 0, 0), tuple(z), ang) * Location(tuple(-b1))
                moved[rk] = rot * moved[rk]
            shift = Location(tuple(pin - pin0))
            moved[(piston, k)] = shift * base[(piston, k)]
            for f in followers:
                if (f, k) in base:
                    moved[(f, k)] = shift * base[(f, k)]


def sweep(job, steps: int = STEPS) -> list[dict[str, Any]]:
    """One check per rotor joint: collisions of the moving bodies over a full turn."""
    out = []
    shapes = job.shapes
    base = {_key(p): p.loc for p in job.placed}
    node = {_key(p): p.node for p in job.placed}
    for joint in rotor_joints(job.design):
        clashes: dict[str, tuple[float, float]] = {}
        moving: set[tuple[str, int]] = set()
        for s in range(1, steps):
            angle = 360.0 * s / steps
            d = copy.deepcopy(job.design)
            m = next(x for x in d["assembly"]["mates"] if x["id"] == joint["id"])
            m["angle"] = float(m.get("angle") or 0) + angle
            placed, _ = place(d, shapes)
            moved = {_key(p): p.loc for p in placed}
            _slider_crank(d, base, moved)
            now = {k for k in moved if k in base and not _same(base[k], moved[k])}
            moving |= now
            bodies = {k: shapes[next(p.part_id for p in job.placed if _key(p) == k)].moved(moved[k]) for k in moved}
            boxes = {k: body.bounding_box(optimal=False) for k, body in bodies.items()}
            for k in now:
                for o in bodies:
                    if o == k or (o in now and o < k) or _fastened_pair(job.design, k[0], o[0]):
                        continue
                    vol = _overlap(bodies[k], bodies[o], boxes[k], boxes[o])
                    if vol > TOL_MM3:
                        pair = " ∩ ".join(sorted((node[k], node[o])))
                        if pair not in clashes or vol > clashes[pair][1]:
                            clashes[pair] = (angle, vol)
        name = f"{joint['a']['instanceId']}↔{joint['b']['instanceId']}"
        if clashes:
            worst = sorted(clashes.items(), key=lambda kv: -kv[1][1])[:8]
            msg = f"{name}: {len(clashes)} collision(s) over a turn: " + "; ".join(f"{p} = {v:.1f} mm³ at {a:g}°" for p, (a, v) in worst)
        else:
            msg = f"{name}: {len(moving)} moving bodies clear over a full turn ({steps} positions)"
        out.append({"id": f"kinematics:{joint['id']}", "scope": "assembly", "status": "fail" if clashes else "pass", "message": msg})
    return out


def _fastened_pair(design, a: str, b: str) -> bool:
    """Bodies bolted or pinned together move together; threads into tapped holes overlap by design."""
    for m in design["assembly"]["mates"]:
        if m["type"] in ("fastened", "coaxial") and {m["a"]["instanceId"], m["b"]["instanceId"]} == {a, b}:
            return True
    return a == b


def _overlap(p, q, b1, b2) -> float:
    if b1.min.X > b2.max.X or b2.min.X > b1.max.X or b1.min.Y > b2.max.Y or b2.min.Y > b1.max.Y or b1.min.Z > b2.max.Z or b2.min.Z > b1.max.Z:
        return 0.0
    common = p.intersect(q)
    if common is None:
        return 0.0
    if isinstance(common, list):
        return sum(getattr(c, "volume", 0.0) for c in common)
    return common.volume


__all__ = ["sweep", "rotor_joints"]
