"""Part and assembly self-checks on a built job."""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

from . import standards as S
from . import workshop
from .families import FAMILIES, expected_bbox, hole_frames, hole_sets

INTERFERENCE_TOL_MM3 = 0.01
# Meshing gears sit at the nominal centre distance with nominal teeth (backlash is a tooth thickness
# allowance), so they touch: up to 0.1 % of the smaller gear's volume is flank contact (measured at
# most 0.02 % for racks and worms). Bevel teeth are an approximate form: up to 0.5 % is a warning.
MESH_CONTACT_SHARE = 0.001


def _check(cid: str, scope: str, status: str, message: str, part_id: str | None = None) -> dict[str, Any]:
    out = {"id": cid, "scope": scope, "status": status, "message": message}
    if part_id:
        out["partId"] = part_id
    return out


def _values(part: dict[str, Any]) -> dict[str, Any]:
    return {p["name"]: p.get("value") for p in part.get("params", []) if p.get("value") is not None}


def _boxes_apart(b1, b2) -> bool:
    return b1.min.X > b2.max.X or b2.min.X > b1.max.X or b1.min.Y > b2.max.Y or b2.min.Y > b1.max.Y or b1.min.Z > b2.max.Z or b2.min.Z > b1.max.Z


def _overlap(a, b) -> float:
    """Common volume of two shapes, solid by solid with a bounding-box filter. Intersecting a compound of
    hundreds of solids (a chain) as a whole made build123d copy every child and ran out of memory."""
    sa, sb = a.solids(), b.solids()
    if len(sa) == 1 and len(sb) == 1:
        sa, sb = [a], [b]
    vol = 0.0
    boxes_b = [(s, s.bounding_box()) for s in sb]
    for x in sa:
        bx = x.bounding_box()
        for y, by in boxes_b:
            if _boxes_apart(bx, by):
                continue
            common = x.intersect(y)
            if common is None:
                continue
            vol += sum(getattr(c, "volume", 0.0) for c in common) if isinstance(common, list) else common.volume
    return vol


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
        elif FAMILIES[part["family"]].mechanism:
            # mechanism families state their envelope per local axis; None axes are not checked
            per_axis = expected_bbox(part["family"], _values(part))
            pairs = [(a, float(e)) for a, e in zip([bb.X, bb.Y, bb.Z], per_axis) if e is not None]
            actual, expected = [a for a, _ in pairs], [e for _, e in pairs]
            tol = [max(0.1, 0.002 * e) for e in expected]
        else:
            expected = sorted(float(x) for x in expected_bbox(part["family"], _values(part)))
            tol = [0.01] * 3
        diffs = [abs(a - e) for a, e in zip(actual, expected)]
        ok = all(d <= t for d, t in zip(diffs, tol))
        fmt = lambda xs: " x ".join(f"{x:.2f}" for x in xs)  # noqa: E731 - local formatter
        out.append(_check(f"{pid}:bbox", "part", "pass" if ok else "fail",
                          f"bbox {fmt(actual)} vs params {fmt(expected)}", pid))
        if part.get('family') in ('y2_motor_frame', 'rubber_isolator'):
            from .mounts import part_checks

            copies = sum(i.get('qty', 1) for i in inst.values() if i.get('partId') == pid)
            for name, status, message in part_checks(part['family'], _values(part), shape, copies):
                out.append(_check(f'{pid}:{name}', 'part', status, message, pid))
        if part.get('family') in ('geneva','cam_follower','four_bar'):
            from .planar import motion_checks

            for name, passed, message in motion_checks(part['family'], _values(part), shape):
                out.append(_check(f'{pid}:{name}', 'part', 'pass' if passed else 'fail', message, pid))
            overlap = sum(_overlap(a,b) for a,b in combinations(shape.children,2))
            out.append(_check(f'{pid}:no_interference','part','pass' if overlap < INTERFERENCE_TOL_MM3 else 'fail', f'Displayed pose overlap {overlap:g} mm³',pid))
        if part.get('family') in ('disc_brake','shoe_brake','jaw_clutch'):
            from .brakes import part_checks

            for name, passed, message in part_checks(part['family'], _values(part), shape):
                out.append(_check(f'{pid}:{name}', 'part', 'pass' if passed else 'fail', message, pid))
            overlap = sum(_overlap(a,b) for a,b in combinations(shape.children,2))
            out.append(_check(f'{pid}:no_interference','part','pass' if overlap < INTERFERENCE_TOL_MM3 else 'fail',f'Displayed pose overlap {overlap:g} mm³',pid))
        if part.get('family') in ('crane_hook','pulley_block','rope_drum','trough_idler'):
            from .hoisting import part_checks

            for name, passed, message in part_checks(part['family'], _values(part), shape):
                out.append(_check(f'{pid}:{name}', 'part', 'pass' if passed else 'fail', message, pid))
            if part['family'] in ('pulley_block','trough_idler'):
                overlap = sum(_overlap(a,b) for a,b in combinations(shape.children,2))
                out.append(_check(f'{pid}:no_interference','part','pass' if overlap < INTERFERENCE_TOL_MM3 else 'fail',f'Internal overlap {overlap:g} mm³',pid))
        if part.get("family") in ("cast_shell", "bent_sheet", "plastic_cover"):
            from .process_parts import evaluated, limits

            for name, passed, message in evaluated(part['family'], _values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
            if part['family'] == 'cast_shell':
                from build123d import Axis

                bottom, top = shape.faces().sort_by(Axis.Z)[0], shape.faces().sort_by(Axis.Z)[-1]
                run = (top.bounding_box().size.X-bottom.bounding_box().size.X)/2
                expected = bb.Z*limits('cast_shell')['draft_run_per_rise']
                out.append(_check(f'{pid}:draft_applied','part','pass' if abs(run-expected)<1e-4 else 'fail',f'Outer top-to-bottom draft run {run:g} mm; expected {expected:g} mm',pid))
        if part.get('family') in workshop.SERIES:
            for name, passed, message in workshop.feature_checks(part['family'], _values(part), shape):
                out.append(_check(f'{pid}:{name}', 'part', 'pass' if passed else 'fail', message, pid))
        if part.get('material') == 'HT250':
            properties = next((r.get('materialProperties') for r in bom(design) if r['partId']==pid), None)
            out.append(_check(f"{pid}:material_from_standard", "part", "pass" if properties else "fail", 'Grey iron class density and separate-bar tensile minimum in BOM', pid))
        if part.get("family") in ("steel_profile", "angle_frame", "tube_frame"):
            from .sections import row

            section = row(_values(part))
            out.append(_check(f"{pid}:profile_from_standard", "part", "pass" if section else "fail", str(section), pid))
            if part["family"] != "steel_profile":
                bars = shape.children
                pairs = [(i, (i+1)%4) for i in range(4)]
                if part["family"] == "tube_frame":
                    pairs += [(4+4*i, rail) for i, rail in enumerate((0,2,0,2))] + [(i, len(bars)-1) for i in range(4)]
                gaps = [bars[i].distance_to(bars[j]) for i,j in pairs]
                out.append(_check(f"{pid}:weld_joints_closed", "part", "pass" if max(gaps)<1e-6 else "fail", f"Largest joint gap {max(gaps):g} mm", pid))
                overlap = sum(_overlap(a,b) for a,b in combinations(bars,2))
                out.append(_check(f"{pid}:no_interference", "part", "pass" if overlap<1e-4 else "fail", f"Internal overlap {overlap:g} mm³", pid))
        if part.get("family") == "helical_spring":
            from . import springs

            for name, passed, message in springs.part_checks(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
        if part.get("family") in ("disc_spring", "leaf_spring"):
            from . import stacked_springs

            checker = stacked_springs.disc_checks if part["family"] == "disc_spring" else stacked_springs.leaf_checks
            for name, passed, message in checker(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
            solids = shape.solids()
            overlap = sum(_overlap(a, b) for i, a in enumerate(solids) for b in solids[i + 1:])
            out.append(_check(f"{pid}:no_interference", "part", "pass" if overlap < 1e-4 else "fail",
                              f"Internal spring pack overlap {overlap:g} mm³; touching surfaces permitted", pid))

        if part.get("family") in ("ball_screw", "ball_nut"):
            from . import ball_screws

            checker = ball_screws.screw_checks if part["family"] == "ball_screw" else ball_screws.nut_checks
            for name, passed, message in checker(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
        if part.get("family") == "valve_manifold":
            from . import manifolds

            for name, passed, message in manifolds.part_checks(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
        if part.get("family") in ("hydraulic_cylinder", "hydraulic_tank", "pneumatic_cylinder", "vacuum_gripper", "pipe_flange_joint", "compression_fitting"):
            from . import hydraulics, piping, pneumatics, tanks

            checker = {"hydraulic_cylinder": hydraulics.part_checks, "hydraulic_tank": tanks.part_checks,
                       "pneumatic_cylinder": pneumatics.part_checks, "vacuum_gripper": pneumatics.gripper_checks,
                       "pipe_flange_joint": piping.flange_checks, "compression_fitting": piping.fitting_checks}[part["family"]]
            for name, passed, message in checker(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "pass" if passed else "fail", message, pid))
            solids = shape.solids()
            overlap = sum(_overlap(a, b) for i, a in enumerate(solids) for b in solids[i + 1:])
            out.append(_check(f"{pid}:no_interference", "part", "pass" if overlap < 1e-4 else "fail",
                              f"Internal overlap of the {part['family']} solids {overlap:g} mm³; touching faces permitted", pid))
        if part.get("family") in ("trapezoidal_screw", "trapezoidal_nut"):
            from . import lead_screws

            checker = lead_screws.screw_checks if part["family"] == "trapezoidal_screw" else lead_screws.nut_checks
            for name, passed, message in checker(_values(part)):
                out.append(_check(f"{pid}:{name}", "part", "warn" if passed is None else "pass" if passed else "fail", message, pid))

    # Interference between placed copies; screws in tapped holes are expected to overlap.
    tapped_pairs = set()
    links = []
    for mate in design["assembly"]["mates"]:
        if mate["type"] not in ("fastened", "coaxial"):
            continue
        a, b = mate["a"], mate["b"]
        pa, pb = parts[inst[a["instanceId"]]["partId"]], parts[inst[b["instanceId"]]["partId"]]
        fast, hole = ((a, pa), (b, pb)) if pa["kind"] == "standard" else ((b, pb), (a, pa))
        if mate["type"] == "coaxial" and (fast[1]["kind"] != "standard" or hole[1]["kind"] != "custom"
                                          or hole[0]["interface"] not in FAMILIES[hole[1]["family"]].hole_interfaces):
            continue
        if hole[1]["kind"] == "custom":
            links.append((mate, fast, hole))
            hs = hole_sets(hole[1]["family"], _values(hole[1])).get(hole[0]["interface"])
            if (hs.type if hs else _values(hole[1]).get("hole_type")) == "tapped":
                tapped_pairs.add(frozenset((fast[0]["instanceId"], hole[0]["instanceId"])))
    clashes = []
    threaded, joint_checks = _stud_anchor_checks(design, parts, inst)
    out += joint_checks
    out += _rivet_checks(design, parts, inst)
    out += _fit_checks(parts)
    out += _end_cap_checks(design, parts, inst)
    out += _lube_checks(design, parts, inst)
    out += _spring_mate_checks(design, parts, inst)
    screwed, screw_checks = _lead_screw_checks(design, parts, inst)
    out += screw_checks
    out += _ball_screw_checks(job, parts, inst)
    out += _linear_guide_checks(job, parts, inst)
    pinned, pin_checks = _pin_checks(job, parts, inst)
    out += pin_checks
    meshes, mesh_checks = _mesh_checks(design, parts, inst)
    out += mesh_checks
    seated, seal_checks = _seal_checks(design, parts, inst)
    out += seal_checks
    out += _belt_checks(design, parts, inst)
    out += _housing_checks(design, parts, inst)
    out += _arrangement_checks(design, parts, inst)
    out += _plain_bearing_checks(design, parts, inst)
    out += _chain_checks(design, parts, inst)
    oil_ports = set()
    for m in design["assembly"]["mates"]:
        for a, b in ((m['a'], m['b']), (m['b'], m['a'])):
            if m['type'] == 'coaxial' and a['interface'] == 'oil_cup' and b['interface'] == 'axis':
                oil_ports.add((a['instanceId'], b['instanceId']))
    boxes = {p.node: p.shape.bounding_box() for p in job.placed}
    for p, q in combinations(job.placed, 2):
        if frozenset((p.instance_id, q.instance_id)) in tapped_pairs | seated | threaded | pinned | screwed:
            continue  # tapped threads and lead screw nuts overlap by design; an O-ring in its groove is squeezed (seal check); a taper pin seats in its reamed hole
        b1, b2 = boxes[p.node], boxes[q.node]
        if b1.min.X > b2.max.X or b2.min.X > b1.max.X or b1.min.Y > b2.max.Y or b2.min.Y > b1.max.Y or b1.min.Z > b2.max.Z or b2.min.Z > b1.max.Z:
            continue
        bearing, cup = (q, p) if (q.instance_id, p.instance_id) in oil_ports else (p, q)
        contact = bearing.shape
        if ((bearing.instance_id, cup.instance_id) in oil_ports and parts[bearing.part_id].get('family') == 'plain_bearing'
                and parts[cup.part_id].get('family') == 'lube_fitting'):
            from build123d import Align, Cylinder, Pos
            from .lubrication import metric

            bv, cv = _values(parts[bearing.part_id]), _values(parts[cup.part_id])
            if cv.get('fitting') == 'oil_cup' and cv['thread'] == bv['oil_cup_thread']:
                thread = Cylinder(metric(cv['thread'])['d'] / 2, cv['thread_length_mm'], align=(Align.CENTER, Align.CENTER, Align.MAX))
                contact = contact - bearing.loc * Pos(0, 0, bv['height_mm']) * thread
        vol = _overlap(contact, cup.shape)
        pair = frozenset((p.instance_id, q.instance_id))
        if pair in meshes:
            small = min(p.shape.volume, q.shape.volume)
            if vol > MESH_CONTACT_SHARE * small:
                clashes.append(f"{p.node} ∩ {q.node} = {vol:.2f} mm³ (meshing gears: more than tooth contact)")
        elif vol > INTERFERENCE_TOL_MM3:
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
        hs = hole_sets(hpart["family"], hv).get(hend["interface"])
        if hs:
            # typed mechanism holes: the drilled size and type come from the hole set
            hv = {"hole_size": hs.size, "hole_type": hs.type,
                  "clearance_diameter_mm": (hs.diameter or S.clearance_hole(hs.size)) if hs.type in ("clearance", "counterbore") else None,
                  "printed_hole": hs.diameter is not None}
            if hs.type == "reamed":
                hv["reamed_diameter_mm"] = S.reamed_hole(hs.size)
            if hs.type == "counterbore":
                hv["counterbore_diameter_mm"], hv["counterbore_depth_mm"] = S.counterbore(hs.size) or (None, None)
        if hv.get("hole_size") and hv.get("hole_size") != size:
            problems.append(f"hole size {hv.get('hole_size')} != screw {size}")
        if hpart["family"] == "spacer" and float(hv.get("inner_diameter_mm") or 0) <= float(d or 0):
            problems.append(f"spacer bore Ø{hv.get('inner_diameter_mm')} does not clear d={d}")
        countersunk = fpart["standard"]["standard"] in S.COUNTERSUNK_STANDARDS
        if hv.get("hole_type") == "countersink":
            sink = S.countersink(fpart["standard"]["standard"], size)
            if sink is None:
                problems.append(f"countersink takes a GB/T 68 / GB/T 70.3 countersunk screw, not {fpart['standard']['standard']}")
            elif abs(float(hv.get("countersink_diameter_mm") or 0) - sink[0]) > 1e-6:
                problems.append(f"countersink Ø{S.fmt(float(hv.get('countersink_diameter_mm') or 0))} != head dk {S.fmt(sink[0])}: the head does not sit flush")
        elif countersunk and hv.get("hole_type") in ("clearance", "counterbore"):
            problems.append(f"{fpart['standard']['standard']} countersunk head needs a countersink, not a {hv.get('hole_type')} hole")
        if hv.get("hole_type") in ("clearance", "counterbore", "countersink"):
            clr = hv.get("clearance_diameter_mm")
            iso = S.clearance_hole(size)
            if clr is None or clr <= d:
                problems.append(f"clearance Ø{clr} does not clear d={d}")
            elif iso and abs(clr - iso) > 1e-6 and not hv.get("printed_hole"):
                problems.append(f"clearance Ø{S.fmt(clr)} differs from ISO 273 medium Ø{S.fmt(iso)}")
        reamed_bolt = fv.get("shank_diameter_mm") is not None
        if hv.get("hole_type") == "reamed":
            if not reamed_bolt:
                problems.append(f"reamed hole Ø{S.fmt(hv['reamed_diameter_mm'])} takes a GB/T 27 fitted bolt, not {fpart['standard']['standard']}")
            elif abs(float(fv["shank_diameter_mm"]) - hv["reamed_diameter_mm"]) > 1e-6:
                problems.append(f"shank ds {S.fmt(fv['shank_diameter_mm'])} != reamed hole Ø{S.fmt(hv['reamed_diameter_mm'])}")
        elif reamed_bolt:
            problems.append(f"GB/T 27 fitted bolt needs a reamed hole of its shank ds {S.fmt(fv['shank_diameter_mm'])}, not a {hv.get('hole_type')} hole")
        if hv.get("hole_type") == "counterbore":
            cb_d, cb_h = hv.get("counterbore_diameter_mm"), hv.get("counterbore_depth_mm")
            hd, hh = fv.get("head_diameter_mm"), fv.get("head_height_mm")
            if hd is None or cb_d is None or cb_d < hd + 0.5:
                problems.append(f"counterbore Ø{cb_d} too small for head Ø{hd}")
            if hh is None or cb_h is None or cb_h < hh:
                problems.append(f"counterbore depth {cb_h} < head height {hh}")
        msg = (f"{size} fitted bolt ↔ {hpart['name']} reamed holes Ø{S.fmt(hv['reamed_diameter_mm'])} = shank ds (GB/T 27, hole H9 / shank h9)"
               if hv.get("hole_type") == "reamed" else
               f"{size} screw ↔ {hpart['name']} holes: clearance Ø{S.fmt(hv.get('clearance_diameter_mm') or 0)}"
               + (f", counterbore Ø{S.fmt(hv['counterbore_diameter_mm'])} x {S.fmt(hv['counterbore_depth_mm'])}" if hv.get("hole_type") == "counterbore" else "")
               + (f", countersink Ø{S.fmt(hv['countersink_diameter_mm'])} 90° (head flush)" if hv.get("hole_type") == "countersink" else ""))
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
        frames = hole_frames(hpart["family"], hv).get(hend["interface"], [])
        if hv.get("hole_pattern") != "match" and frames:
            expected = len(frames) * sum(i["qty"] for i in inst.values() if i["partId"] == hpart["id"])
            qty = inst[fend["instanceId"]]["qty"]
            out.append(_check(f"{mid}:count", "assembly", "pass" if qty == expected else "fail",
                              f"{qty} screws for {expected} holes in {hpart['name']}.{hend['interface']}", fpart["id"]))

    out += _through_bolt_checks(design, parts, inst)

    rows = bom(design)
    nodes = len(job.placed)
    total = sum(r["qty"] for r in rows)
    bom_ok = nodes == total and all(r["partId"] in parts for r in rows)
    out.append(_check("assembly:bom", "assembly", "pass" if bom_ok else "fail",
                      f"BOM {len(rows)} lines / {total} pcs; {nodes} bodies placed: "
                      + ", ".join(f"{r['designation']} x{r['qty']}" for r in rows)))
    for note in job.notes:
        out.append(_check(f"assembly:layout:{len(out)}", "assembly", "warn", note))
    if not clashes:
        from .kinematics import sweep

        out += sweep(job)  # functional check: rotors turn a full revolution without collisions
    return out


# Engineering practice, labelled (not a table of GB/T 3452.3): installed O-ring stretch on a piston
# groove up to 6 %; the squeeze (d2 - t) / d2 that the standard's depths give is 15-30 %.
MAX_STRETCH = 0.06
SQUEEZE = (0.08, 0.32)


def _housing_checks(design, parts, inst) -> list[dict[str, Any]]:
    """One check per bearing mated to an SN plummer block's seat: the seat diameter and width and the
    bearings GB/T 7813 lists for the housing."""
    from . import housings
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        brg = next((p for _, p in ends if p["kind"] == "standard" and S.table()["standards"].get(p["standard"]["standard"], {}).get("kind") == "bearing"), None)
        box = next((p for e, p in ends if p["kind"] == "custom" and e["interface"] in ("seat", "axis", "bore")
                    and resolve_family(p.get("family") or "") == "plummer_block"), None)
        if brg is None or box is None:
            continue
        row = housings.sn_row(_values(box))
        if row is None:
            continue
        problems = housings.seat_check(row, _values(brg), brg["standard"]["designation"])
        msg = f"{brg['standard']['designation']} in {row['designation']}: D {S.fmt(row['D'])}, width {S.fmt(_values(brg).get('width_mm') or 0)} <= g {S.fmt(row['g'])}"
        out.append(_check(f"{m['id']}:seat", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg))
    return out


def _arrangement_checks(design, parts, inst) -> list[dict[str, Any]]:
    """One check per bearing_pair mated coaxial to a shaft: the shaft takes the bearing bore, plus the
    arrangement's own table checks (shoulders, nut thread and face, load centre spans)."""
    from . import arrangements
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        ends = [parts[inst[m[e]["instanceId"]]["partId"]] for e in ("a", "b") if m[e]["instanceId"] in inst]
        pair = next((p for p in ends if p["kind"] == "custom" and resolve_family(p.get("family") or "") == "bearing_pair"), None)
        shaft = next((p for p in ends if p is not pair and p["kind"] == "custom" and resolve_family(p.get("family") or "") == "shaft"), None)
        if pair is None or shaft is None or arrangements.bearing_row(_values(pair)) is None:
            continue
        v = _values(pair)
        problems = arrangements.problems(v, shaft_diameter=float(_values(shaft).get("diameter_mm") or 0))
        lay = arrangements.layout(v)
        r = lay["row"]
        msg = (f"{r['designation']} pair {lay['arrangement']} on Ø{S.fmt(r['d'])}: load centre span {S.fmt(round(lay['span'], 2))}, "
               f"shaft shoulder >= da {S.fmt(r['da_min'])}, housing shoulder <= Da {S.fmt(r['Da_max'])}")
        out.append(_check(f"{m['id']}:arrangement", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg))
    return out


def _plain_bearing_checks(design, parts, inst) -> list[dict[str, Any]]:
    """One check per shaft mated coaxial to a JB/T 2560 plain bearing: running clearance in the H8 bore,
    the JB/ZQ 4613 bush filling the housing, and an open oil path from the oil cup to the bore."""
    from . import plain
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        ends = [parts[inst[m[e]["instanceId"]]["partId"]] for e in ("a", "b") if m[e]["instanceId"] in inst]
        brg = next((p for p in ends if p["kind"] == "custom" and resolve_family(p.get("family") or "") == "plain_bearing"), None)
        shaft = next((p for p in ends if p is not brg and p["kind"] == "custom" and resolve_family(p.get("family") or "") == "shaft"), None)
        if brg is None or shaft is None or plain.rows_for(_values(brg)) is None:
            continue
        h, b = plain.rows_for(_values(brg))
        problems = plain.problems(_values(brg), float(_values(shaft).get("diameter_mm") or 0))
        msg = (f"{h['designation']}: journal in bush Ø{S.fmt(b['d'])} H8 (clearance), bush {S.fmt(b['D'])} x {S.fmt(b['B_oil'])}, "
               f"oil path {h['oil_cup_thread']} -> Ø{S.fmt(b['oil_hole_d1'])} open")
        out.append(_check(f"{m['id']}:plain_bearing", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg))
    return out


def _seal_checks(design, parts, inst) -> tuple[set[frozenset], list[dict[str, Any]]]:
    """One check per O-ring seated in a gland's groove: the section matches the gland, the stretch
    on a piston groove and the squeeze; returns the seated instance pairs, which skip interference."""
    from .families import resolve_family

    seated: set[frozenset] = set()
    out = []
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        ring = next((p for _, p in ends if p["kind"] == "standard" and p["standard"]["standard"] == "GB/T 3452.1"), None)
        gland = next(((e, p) for e, p in ends if p["kind"] == "custom" and (
            e["interface"] == "groove" and resolve_family(p.get("family") or "") in ("o_ring_piston", "o_ring_rod_gland")
            or e["interface"] in ("piston_groove", "rod_groove") and p.get("family") in ("hydraulic_cylinder", "pneumatic_cylinder"))), None)
        if ring is None or gland is None:
            continue
        seated.add(frozenset(e["instanceId"] for e, _ in ends))
        rv, gv = _values(ring), _values(gland[1])
        family = resolve_family(gland[1].get("family") or "")
        if family in ("hydraulic_cylinder", "pneumatic_cylinder"):
            from . import hydraulics, pneumatics

            gv = (hydraulics if family == "hydraulic_cylinder" else pneumatics).gland_values(gv, gland[0]["interface"])
            family = gv["family"]
        d1, d2 = rv.get("inner_diameter_mm"), rv.get("cross_section_mm")
        t, gd = gv.get("groove_depth_mm"), gv.get("groove_diameter_mm")
        cid, name = f"{m['id']}:seal", f"{ring['name']} in {gland[1]['name']}"
        if None in (d1, d2, t, gd):
            out.append(_check(cid, "assembly", "fail", f"{name}: O-ring or groove dimensions missing"))
            continue
        problems = []
        if abs(d2 - float(gv.get("o_ring_section_mm") or 0)) > 1e-6:
            problems.append(f"section {S.fmt(d2)} mm but the groove is for {gv.get('o_ring_section_mm')} mm")
        squeeze = (d2 - t) / d2
        if not SQUEEZE[0] <= squeeze <= SQUEEZE[1]:
            problems.append(f"squeeze {squeeze:.0%} outside {SQUEEZE[0]:.0%}-{SQUEEZE[1]:.0%}")
        if family == "o_ring_piston":
            stretch = gd / d1 - 1
            if stretch < 0:
                problems.append(f"inside diameter {S.fmt(d1)} mm is larger than the groove {S.fmt(gd)} mm: the ring sits loose")
            elif stretch > MAX_STRETCH:
                problems.append(f"stretch {stretch:.1%} over {MAX_STRETCH:.0%}")
            fit = f"stretch {stretch:.1%}"
        else:
            rod = float(gv.get("rod_diameter_mm") or 0)
            if d1 < rod:
                problems.append(f"inside diameter {S.fmt(d1)} mm is smaller than the rod {S.fmt(rod)} mm")
            fit = f"rod {S.fmt(rod)} mm"
        msg = f"{name}: d1 {S.fmt(d1)} x d2 {S.fmt(d2)}, groove depth {S.fmt(t)} mm, squeeze {squeeze:.0%}, {fit}"
        out.append(_check(cid, "assembly", "fail" if problems else "pass", msg + ("; " + "; ".join(problems) if problems else "")))
    return seated, out


def _belt_checks(design, parts, inst) -> list[dict[str, Any]]:
    """One check per belt mate (handbook table 14-1-15): same groove type, standard datum diameters,
    0.7 (dd1 + dd2) <= a < 2 (dd1 + dd2), wrap angle of the small pulley >= 120 deg (a warning down
    to 90), and a belt part on the pulleys that matches them."""
    from . import belts as Bt
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        if m["type"] != "belt" or m["a"]["instanceId"] not in inst or m["b"]["instanceId"] not in inst:
            continue
        pa, pb = (parts[inst[m[e]["instanceId"]]["partId"]] for e in ("a", "b"))
        cid = f"{m['id']}:belt"
        fams = {resolve_family(p.get("family") or "") for p in (pa, pb)}
        if fams == {"timing_pulley"}:
            out.append(_timing_check(cid, m, pa, pb, parts))
            continue
        if fams != {"v_belt_pulley"}:
            out.append(_check(cid, "assembly", "fail", "a belt mate joins two v_belt_pulley or two timing_pulley parts"))
            continue
        va, vb = _values(pa), _values(pb)
        d1, d2, a = float(va["datum_diameter_mm"]), float(vb["datum_diameter_mm"]), float(m.get("offset") or 0)
        problems, warns = [], []
        if str(va["groove_type"]).upper() != str(vb["groove_type"]).upper():
            problems.append(f"groove types differ: {va['groove_type']} and {vb['groove_type']}")
        if a <= 0:
            out.append(_check(cid, "assembly", "fail", f"{pa['name']} ↔ {pb['name']}: belt mate needs the centre distance as offset"))
            continue
        x = Bt.belt_layout(d1, d2, a)
        lo, hi = x["a_range"]
        if not lo <= a < hi:
            problems.append(f"centre distance {S.fmt(a)} mm outside 0.7(dd1+dd2) .. 2(dd1+dd2) = {S.fmt(round(lo, 1))} .. {S.fmt(round(hi, 1))} mm")
        if x["alpha1"] < 90:
            problems.append(f"wrap angle {x['alpha1']:.0f}° under 90°")
        elif x["alpha1"] < 120:
            warns.append(f"wrap angle {x['alpha1']:.0f}° under 120°: increase the centre distance or add an idler")
        belt = next((p for p in parts.values() if resolve_family(p.get("family") or "") == "v_belt"), None)
        bv = _values(belt) if belt else {}
        x = Bt.drive_design(str(va["groove_type"]).upper(), d1, d2, a, float(bv.get("power_kW") or 0) or None,
                            float(bv.get("drive_speed_rpm") or 0) or None, float(bv.get("service_factor") or 1))
        if x["Ld_std"] and abs(x["a_std"] - a) > 0.5:
            warns.append(f"Ld0 {x['Ld']:.0f} mm is not a standard length: use Ld {x['Ld_std']:g} mm at a = {x['a_std']:.1f} mm")
        if x.get("z"):
            grooves = min(int(va.get("grooves") or 1), int(vb.get("grooves") or 1))
            belts = sum(int(i.get("qty") or 1) for i in inst.values() if belt and i["partId"] == belt["id"])
            if x["z"] > grooves:
                problems.append(f"{x['z']} belts needed for {S.fmt(float(bv['power_kW']))} kW but the pulleys have {grooves} grooves")
            elif x["z"] > belts:
                warns.append(f"{x['z']} belts needed for {S.fmt(float(bv['power_kW']))} kW, {belts} modelled")
        elif bv.get("power_kW") and not x.get("P1"):
            warns.append("no rating in tables 14-1-18/19 for this diameter and speed")
        if belt:
            bv = _values(belt)
            fit = {float(bv.get("drive_datum_diameter_mm") or 0), float(bv.get("driven_datum_diameter_mm") or 0)} == {d1, d2}
            if not fit or abs(float(bv.get("centre_distance_mm") or 0) - a) > 1e-6 or str(bv.get("belt_type")).upper() != str(va["groove_type"]).upper():
                problems.append(f"belt {belt['name']} does not match the pulleys (type, diameters or centre distance)")
        msg = (f"{pa['name']} ↔ {pb['name']}: {va['groove_type']} dd {S.fmt(d1)}/{S.fmt(d2)}, a {S.fmt(a)} mm, "
               f"wrap {x['alpha1']:.0f}°, datum length Ld0 {x['Ld']:.0f} mm" + (f", standard Ld {x['Ld_std']:g} (KL {x['KL']:g})" if x["Ld_std"] else "")
               + (f", {x['z']} belts for {S.fmt(float(bv['power_kW']))} kW (P1 {x['P1']:.2f} kW, Kα {x['Ka']:.2f})" if x.get("z") else ""))
        status = "fail" if problems else "warn" if warns else "pass"
        out.append(_check(cid, "assembly", status, msg + ("; " + "; ".join(problems + warns) if problems or warns else "")))
    return out


def _timing_check(cid, m, pa, pb, parts) -> dict[str, Any]:
    """Synchronous belt drive (table 14-1-65): same belt type and width, 0.7 (d1 + d2) <= a <= 2 (d1 + d2),
    a whole number of belt teeth, at least 6 teeth in mesh on the small pulley, a matching belt part."""
    from . import timing as Tm
    from .families import resolve_family

    va, vb = _values(pa), _values(pb)
    b = Tm.belt(va)
    a = float(m.get("offset") or 0)
    if b is None or a <= 0:
        return _check(cid, "assembly", "fail", f"{pa['name']} ↔ {pb['name']}: belt mate needs the centre distance as offset and a standard belt type")
    z1, z2 = int(va["teeth"]), int(vb["teeth"])
    problems, warns = [], []
    if str(va["belt_type"]).upper() != str(vb["belt_type"]).upper() or Tm._width(va, b) != Tm._width(vb, Tm.belt(vb) or b):
        problems.append(f"belt types or widths differ: {va['belt_type']} and {vb['belt_type']}")
    x = Tm.layout(b, z1, z2, a)
    lo, hi = x["a_range"]
    if not lo <= a <= hi:
        problems.append(f"centre distance {S.fmt(a)} mm outside 0.7(d1+d2) .. 2(d1+d2) = {S.fmt(round(lo, 1))} .. {S.fmt(round(hi, 1))} mm")
    if abs(x["teeth"] - round(x["teeth"])) > 0.02:
        warns.append(f"belt would have {x['teeth']:.2f} teeth: pick a standard belt with a whole number and adjust the centre distance")
    if x["in_mesh"] < 6:
        problems.append(f"only {x['in_mesh']:.1f} teeth in mesh on the small pulley (at least 6)")
    belt = next((q for q in parts.values() if resolve_family(q.get("family") or "") == "timing_belt"), None)
    if belt:
        bv = _values(belt)
        if (str(bv.get("belt_type")).upper() != str(va["belt_type"]).upper() or {int(bv.get("drive_teeth") or 0), int(bv.get("driven_teeth") or 0)} != {z1, z2}
                or abs(float(bv.get("centre_distance_mm") or 0) - a) > 1e-6 or abs(float(bv.get("direction_deg") or 0) - float(m.get("angle") or 0)) > 1e-6):
            problems.append(f"belt {belt['name']} does not match the pulleys (type, teeth, centre distance or direction)")
    msg = (f"{pa['name']} ↔ {pb['name']}: {b['designation']} z {z1}/{z2}, a {S.fmt(a)} mm, pitch length {x['Lp']:.1f} mm = {x['teeth']:.2f} teeth, "
           f"{x['in_mesh']:.1f} teeth in mesh")
    return _check(cid, "assembly", "fail" if problems else "warn" if warns else "pass", msg + ("; " + "; ".join(problems + warns) if problems or warns else ""))


def _chain_checks(design, parts, inst) -> list[dict[str, Any]]:
    """One check per chain mate (table 14-2-2): same chain number and strands, z1 >= 17 and z2 <= 114,
    centre distance within a0 min .. 80 p (30-50 p recommended), even link count, wrap angle >= 120
    deg, and a chain part on the sprockets that matches them."""
    from . import chains as Ch
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        if m["type"] != "chain" or m["a"]["instanceId"] not in inst or m["b"]["instanceId"] not in inst:
            continue
        pa, pb = (parts[inst[m[e]["instanceId"]]["partId"]] for e in ("a", "b"))
        cid = f"{m['id']}:chain"
        if not all(resolve_family(p.get("family") or "") == "sprocket" for p in (pa, pb)):
            out.append(_check(cid, "assembly", "fail", "a chain mate joins two sprocket parts"))
            continue
        va, vb = _values(pa), _values(pb)
        a = float(m.get("offset") or 0)
        c = Ch.chain(va)
        if a <= 0 or c is None:
            out.append(_check(cid, "assembly", "fail", f"{pa['name']} ↔ {pb['name']}: chain mate needs the centre distance as offset and a GB/T 1243 chain"))
            continue
        p, z1, z2 = c["p"], int(va["teeth"]), int(vb["teeth"])
        problems, warns = [], []
        if str(va["chain_number"]).upper() != str(vb["chain_number"]).upper() or int(va.get("strands") or 1) != int(vb.get("strands") or 1):
            problems.append(f"chain numbers or strands differ: {va['chain_number']} and {vb['chain_number']}")
        if min(z1, z2) < 17:
            warns.append(f"small sprocket has {min(z1, z2)} teeth, under the recommended 17")
        if max(z1, z2) > 114:
            problems.append(f"large sprocket has {max(z1, z2)} teeth, over 114")
        lo, hi = Ch.centre_range(p, z1, z2)
        da = (Ch.sprocket_dims(va)["da"] + Ch.sprocket_dims(vb)["da"]) / 2
        if a <= da or a < lo:
            problems.append(f"centre distance {S.fmt(a)} mm under the minimum {S.fmt(round(max(lo, da), 1))} mm")
        elif a > hi:
            problems.append(f"centre distance {S.fmt(a)} mm over 80 p = {S.fmt(round(hi, 1))} mm without a tensioner")
        elif not 30 * p <= a <= 50 * p:
            warns.append(f"centre distance {a / p:.1f} p outside the recommended 30-50 p")
        X = Ch.link_count(p, z1, z2, a)
        even = 2 * math.ceil(X / 2)
        if abs(X - round(X)) > 0.05 or round(X) % 2:
            warns.append(f"link count {X:.2f} is not an even whole number: use {even} links (cranked links lose 20 % strength)")
        wrap = 180 - (max(z1, z2) - min(z1, z2)) * p / (math.pi * a) * 57.3
        if wrap < 120:
            problems.append(f"wrap angle {wrap:.0f}° under 120°")
        ch = next((q for q in parts.values() if resolve_family(q.get("family") or "") == "roller_chain"), None)
        if ch:
            cv = _values(ch)
            fit = (str(cv.get("chain_number")).upper() == str(va["chain_number"]).upper() and {int(cv.get("drive_teeth") or 0), int(cv.get("driven_teeth") or 0)} == {z1, z2}
                   and abs(float(cv.get("centre_distance_mm") or 0) - a) < 1e-6 and abs(float(cv.get("direction_deg") or 0) - float(m.get("angle") or 0)) < 1e-6)
            if not fit:
                problems.append(f"chain {ch['name']} does not match the sprockets (number, teeth, centre distance or direction)")
        msg = f"{pa['name']} ↔ {pb['name']}: {c['designation']} z {z1}/{z2}, a {S.fmt(a)} mm = {a / p:.1f} p, links X {X:.2f}, wrap {wrap:.0f}°"
        status = "fail" if problems else "warn" if warns else "pass"
        out.append(_check(cid, "assembly", status, msg + ("; " + "; ".join(problems + warns) if problems or warns else "")))
    return out


def _mesh_checks(design, parts, inst) -> tuple[dict[frozenset, bool], list[dict[str, Any]]]:
    """One check per mesh mate (module, hand, ring size, pairing; centre distance and backlash) and the
    instance pairs that mesh, with True for bevel pairs."""
    from . import gears as G
    from .families import resolve_family

    pairs: dict[frozenset, bool] = {}
    out = []
    for m in design["assembly"]["mates"]:
        if m["type"] != "mesh" or m["a"]["instanceId"] not in inst or m["b"]["instanceId"] not in inst:
            continue
        pa, pb = (parts[inst[m[e]["instanceId"]]["partId"]] for e in ("a", "b"))
        fa, fb = (resolve_family(p.get("family") or "") or "" for p in (pa, pb))
        va, vb = _values(pa), _values(pb)
        pairs[frozenset((m["a"]["instanceId"], m["b"]["instanceId"]))] = fa == fb == "bevel_gear"
        problems = G.mesh_problems(fa, va, fb, vb)
        if problems:
            out.append(_check(f"{m['id']}:mesh", "assembly", "fail", f"{pa['name']} ↔ {pb['name']}: " + "; ".join(problems)))
            continue
        (fa, va), (fb, vb) = G.as_gear(fa, va), G.as_gear(fb, vb)
        ra, rb = G.pitch_diameter(fa, va) / 2, G.pitch_diameter(fb, vb) / 2
        shift = float(va.get("profile_shift_mm") or 0) + float(vb.get("profile_shift_mm") or 0)
        a = (abs(ra - rb) if "internal_gear" in (fa, fb) else ra + rb) + shift
        msg = f"{pa['name']} ↔ {pb['name']}: m{S.fmt(float(va['module_mm']))}"
        if fa != "rack" and fb != "rack" and "bevel_gear" not in (fa, fb):
            msg += (f", centre distance {S.fmt(round(a, 3))} mm; tooth thickness allowance for backlash"
                    f" j_bn ≥ {G.min_backlash(float(va['module_mm']), a):.3f} mm (ISO/TR 10064-2)")
        out.append(_check(f"{m['id']}:mesh", "assembly", "pass", msg))
    return pairs, out


def _hole_kind(part: dict[str, Any], iface: str) -> tuple[str | None, str | None, float | None]:
    """(hole type, thread size, drilled diameter) of a custom part's hole interface."""
    hs = hole_sets(part["family"], _values(part)).get(iface)
    v = _values(part)
    if hs:
        return hs.type, hs.size, hs.diameter or S.clearance_hole(hs.size)
    return v.get("hole_type"), v.get("hole_size"), v.get("clearance_diameter_mm") or v.get("tap_drill_diameter_mm")


def _stud_anchor_checks(design, parts, inst) -> tuple[set[frozenset], list[dict[str, Any]]]:
    """A stud joint mated to a tapped part: engagement of bm for that part's material (table 6-1-105 note
    5), the hole's thread, the clamp and the nut end thread; its thread overlaps the tapped hole by design.
    An anchor bolt mated to a machine base: exposed length (table 1-12-5), embedment (table 1-12-8), base
    hole and the stated base thickness against the base part."""
    from . import fasteners
    from .analysis import _material_class
    from .families import resolve_family

    pairs, out = set(), []
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        fam = {id(p): resolve_family(p.get("family") or "") if p["kind"] == "custom" else None for _, p in ends}
        joint = next(((e, p) for e, p in ends if fam[id(p)] in ("stud_joint", "anchor_bolt")), None)
        host = next(((e, p) for e, p in ends if joint and p is not joint[1] and fam[id(p)] and fam[id(p)] not in ("stud_joint", "anchor_bolt")), None)
        if joint is None or host is None or not host[0]["interface"].endswith("holes"):
            continue
        (je, jp), (he, hp) = joint, host
        typ, size, dia = _hole_kind(hp, he["interface"])
        v = _values(jp)
        if fam[id(jp)] == "stud_joint":
            if fasteners.stud_row(v) is None:
                continue
            if typ == "tapped":
                pairs.add(frozenset((je["instanceId"], he["instanceId"])))
            mat = _material_class(hp.get("material")) if typ == "tapped" else None
            problems = fasteners.stud_problems(v, mat, size if typ == "tapped" else None)
            if typ != "tapped":
                problems.append(f"{hp['name']}.{he['interface']} is a {typ} hole: mate the stud to the tapped part")
            x = fasteners.stud_row(v)
            k = fasteners.SCREW_IN.get(mat or str(v.get("screw_in_material") or "steel"), (None, 1.0, ""))
            msg = (f"{x['standard']} {v['thread_size']}x{S.fmt(x['l'])}: bm {S.fmt(x['bm'])} >= {S.fmt(k[1])}d into {hp['name']} ({k[2] or 'steel'}), "
                   f"clamp {S.fmt(x['clamp'])} + washer + nut + 2P <= l, thread b {S.fmt(x['b'])} below the washer seat")
            out.append(_check(f"{m['id']}:engagement_length", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, jp["id"]))
        else:
            if fasteners.anchor_row(v) is None:
                continue
            problems = fasteners.anchor_problems(v, float(dia) if dia else None)
            tp = FAMILIES[fam[id(hp)]].thickness_param
            if tp and _values(hp).get(tp) is not None and abs(float(_values(hp)[tp]) - float(v["base_thickness_mm"])) > 1e-6:
                problems.append(f"base_thickness_mm {S.fmt(float(v['base_thickness_mm']))} != {hp['name']} {tp} {S.fmt(float(_values(hp)[tp]))}")
            x = fasteners.anchor_row(v)
            msg = (f"GB/T 799 {v['thread_size']}x{S.fmt(x['l'])}: exposed {S.fmt(x['exposed'])} above {hp['name']} (table 1-12-5), "
                   f"embedment {S.fmt(x['embed'])}" + (f" >= {S.fmt(x['embed_min'])} (table 1-12-8)" if x["embed_min"] else "") + f", hole Ø{S.fmt(float(dia or 0))} clears d")
            out.append(_check(f"{m['id']}:exposed_length", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, jp["id"]))
    return pairs, out


def _rivet_checks(design, parts, inst) -> list[dict[str, Any]]:
    """A rivet mated into a riveted lap: the row's pitch and edge distances against GB/T 152.1 (table 6-2-2,
    note 3 for non-ferrous sheets), the rivet's type and diameter against the lap's holes, its copies
    against the lap's rivet count, and its grip against the two sheets (table 6-2-16 grip range, or the
    solid rivet length of table 6-2-3)."""
    from . import rivets
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        fam = {id(p): resolve_family(p.get("family") or "") if p["kind"] == "custom" else None for _, p in ends}
        rivet = next(((e, p) for e, p in ends if fam[id(p)] == "rivet"), None)
        lap = next(((e, p) for e, p in ends if fam[id(p)] == "riveted_lap"), None)
        if rivet is None or lap is None or lap[0]["interface"] != "rivet_holes":
            continue
        (re_, rp), (le, lp) = rivet, lap
        rv, lv = _values(rp), _values(lp)
        if rivets.limits(lv) is None or rivets.rivet_row(rv) is None:
            continue
        x = rivets.lap_dims(lv)
        problems = rivets.lap_problems(lv)
        if rivets.rivet_type(rv) != rivets.rivet_type(lv) or abs(float(rv["diameter_mm"]) - float(lv["rivet_diameter_mm"])) > 1e-9:
            problems.append(f"{rp['name']} is a {rivets.rivet_type(rv)} Φ{S.fmt(float(rv['diameter_mm']))} rivet, the holes take {rivets.rivet_type(lv)} Φ{S.fmt(float(lv['rivet_diameter_mm']))}")
        if inst[re_["instanceId"]]["qty"] != x["n"]:
            problems.append(f"{inst[re_['instanceId']]['qty']} rivets for {x['n']} holes")
        lim = rivets.limits(lv)
        msg = (f"{x['n']} rivets, t {S.fmt(x['p'])} in {lim['pitch'][0]:.2f}..{lim['pitch'][1]:.2f}, e1 {S.fmt(x['e1'])} in {lim['e1'][0]:.2f}..{lim['e1'][1]:.2f}, "
               f"e2 {S.fmt(x['e2'])} in {lim['e2'][0]:.2f}..{lim['e2'][1]:.2f} (GB/T 152.1 table 6-2-2), holes Ø{S.fmt(x['d0'])}")
        out.append(_check(f"{m['id']}:edge_distance", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, lp["id"]))
        grip = x["t1"] + x["t2"]
        problems = rivets.rivet_problems(rv, grip)
        r = rivets.rivet_row(rv)
        msg = (f"{rivets.BLIND} Φ{S.fmt(r['d'])}x{S.fmt(r['l'])}: grip {S.fmt(grip)} in {S.fmt(r['grip_range'][0])}..{S.fmt(r['grip_range'][1])} (table 6-2-16)" if r["type"] == "blind"
               else f"{rivets.SOLID} {S.fmt(r['d'])}x{S.fmt(r['l'])}: l >= {r['need']:.2f} (table 6-2-3), Σδ {S.fmt(grip)} <= 5d")
        out.append(_check(f"{m['id']}:grip_range", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, rp["id"]))
    return out


def _fit_checks(parts) -> list[dict[str, Any]]:
    """A fitted pair's limit clearances against its intent (GB/T 1800.2): clearance_positive for a
    clearance fit, interference_designed for an interference fit; a spline joint's size, zones and fits
    against GB/T 1144 and GB/T 1800.2 (spline_from_standard)."""
    from . import fits
    from .families import resolve_family

    out = []
    for pid, p in parts.items():
        fam = resolve_family(p.get("family") or "") if p["kind"] == "custom" else None
        v = _values(p)
        if fam == "fitted_pair" and fits.pair_fit(v):
            f = fits.pair_fit(v)
            name = {"clearance": "clearance_positive", "interference": "interference_designed"}.get(v.get("fit_intent") or f["kind"], "fit_kind")
            problems = fits.pair_problems(v)
            if name == "clearance_positive" and f["min_clearance"] < 0:
                problems.append(f"minimum clearance {S.fmt(f['min_clearance'])} µm < 0")
            if name == "interference_designed" and f["max_clearance"] >= 0:
                problems.append(f"maximum clearance {S.fmt(f['max_clearance'])} µm >= 0: no interference guaranteed")
            msg = f"Ø{S.fmt(float(v['nominal_diameter_mm']))} {f['label']}: {fits._fmt_fit(f)} (GB/T 1800.2 ES {f['ES']:+g}, EI {f['EI']:+g}, es {f['es']:+g}, ei {f['ei']:+g} µm)"
            out.append(_check(f"{pid}:{name}", "part", "fail" if problems else "pass", "; ".join(problems) if problems else msg, pid))
        elif fam == "spline_joint" and fits.spline_row(v):
            problems = fits.spline_problems(v)
            msg = (f"{fits.spline_label(v)}: " + ", ".join(f"{k} {fs['label']} {fits._fmt_fit(fs)}" for k, fs in fits.spline_fits(v).items())) if not problems else ""
            out.append(_check(f"{pid}:spline_from_standard", "part", "fail" if problems else "pass", "; ".join(problems) if problems else msg, pid))
    return out


def _end_cap_checks(design, parts, inst) -> list[dict[str, Any]]:
    """A seal end cap's seat or grooves against its table (seal_from_standard for a lip seal seat,
    groove_from_standard for felt and labyrinth grooves), and per GB/T 13871.1 seal mated to a cap's
    seal_seat the seal against the seat and the shaft (seal_bore_fit)."""
    from . import seals
    from .families import resolve_family

    out = []
    caps = {pid for pid, p in parts.items() if p["kind"] == "custom" and resolve_family(p.get("family") or "") == "seal_end_cap"}
    for pid in caps:
        v = _values(parts[pid])
        if seals.seal_row(v) is None or seals.cap_row(v) is None:
            continue
        name, problems, msg = seals.cap_problems(v)
        out.append(_check(f"{pid}:{name}", "part", "fail" if problems else "pass", "; ".join(problems) if problems else msg, pid))
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        seal = next((p for _, p in ends if p["kind"] == "standard" and p["standard"]["standard"] == seals.LIP), None)
        cap = next((p for e, p in ends if p["id"] in caps and e["interface"] == "seal_seat"), None)
        if seal is None or cap is None:
            continue
        sv, cv = _values(seal), _values(cap)
        x = seals.cap(cv)
        problems = []
        if abs(float(sv.get("outer_diameter_mm") or 0) - x["seat_d"]) > 1e-6:
            problems.append(f"seal D {S.fmt(float(sv.get('outer_diameter_mm') or 0))} != seat Ø{S.fmt(x['seat_d'])}")
        if abs(float(sv.get("inner_diameter_mm") or 0) - x["d"]) > 1e-6:
            problems.append(f"seal d1 {S.fmt(float(sv.get('inner_diameter_mm') or 0))} != shaft Ø{S.fmt(x['d'])}")
        if float(sv.get("width_mm") or 0) > x["seat_depth"] + 1e-6:
            problems.append(f"seal width {S.fmt(float(sv.get('width_mm') or 0))} > seat depth {S.fmt(x['seat_depth'])}")
        msg = (f"{seal['standard']['designation']} in {cap['name']}: seat Ø{S.fmt(x['seat_d'])} x {S.fmt(x['seat_depth'])} deep, shaft Ø{S.fmt(x['d'])}"
               f" ({seals.LIP} a_min {S.fmt(x['seal']['a_min'])})")
        out.append(_check(f"{m['id']}:seal_bore_fit", "assembly", "fail" if problems else "pass", msg + ("; " + "; ".join(problems) if problems else ""), cap["id"]))
    return out


def _spring_mate_checks(design, parts, inst) -> list[dict[str, Any]]:
    from . import springs, stacked_springs

    out = []
    for mate in design["assembly"]["mates"]:
        if mate["type"] != "coaxial":
            continue
        ends = [(mate[e], parts[inst[mate[e]["instanceId"]]["partId"]]) for e in ("a", "b")]
        spring = next(((e, p) for e, p in ends if p.get("family") in ("helical_spring", "disc_spring", "leaf_spring")), None)
        shaft = next((p for _, p in ends if p.get("family") == "shaft"), None)
        if spring is None or shaft is None:
            continue
        end, part = spring
        v, sv = _values(part), _values(shaft)
        if part["family"] in ("disc_spring", "leaf_spring"):
            if part["family"] == "disc_spring" and end["interface"] == "axis":
                bore = stacked_springs.disc_row(v)["d"]
                maximum = bore - stacked_springs.guide_clearance(bore)
            elif part["family"] == "leaf_spring" and end["interface"].startswith("eye_"):
                maximum = float(v["eye_bore_mm"])
            else:
                continue
            diameter = float(sv["diameter_mm"])
            out.append(_check(f"{mate['id']}:guide_clearance", "assembly", "pass" if diameter <= maximum + 1e-9 else "fail",
                              f"Shaft {diameter:g} <= limit {maximum:g} mm; disc clearance assumes diametral difference; leaf eye nominal fit only", part["id"]))
            continue
        d, D, _, _, _, _ = springs.dimensions(v)
        bore = D - d
        row = springs.spring_row(v)
        if end["interface"] == "axis":
            maximum = row["mandrel_max"] if row and v["spring_type"] != "torsion" else bore
        elif end["interface"].startswith("hook_"):
            maximum = D - 2 * d  # engineering clearance for the simplified open hook
        else:
            continue
        diameter = float(sv["diameter_mm"])
        passed = diameter <= maximum if maximum < bore else diameter < maximum
        out.append(_check(f"{mate['id']}:guide_clearance", "assembly", "pass" if passed else "fail",
                          f"Shaft {diameter:g} mm; {end['interface']} limit {maximum:g} mm; "
                          "unloaded clearance only, torsional contraction not certified", part["id"]))
    return out


def _lube_checks(design, parts, inst) -> list[dict[str, Any]]:
    """Per lube fitting mated to a housing wall port: thread, port and engagement (thread_hole_size)."""
    from . import lubrication
    from .families import resolve_family

    out = []
    for m in design["assembly"]["mates"]:
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        fam = lambda p: resolve_family(p.get("family") or "") if p["kind"] == "custom" else None  # noqa: E731 - local lookup
        fit = next((p for _, p in ends if fam(p) == "lube_fitting"), None)
        wall = next(((e, p) for e, p in ends if fam(p) in ("housing_wall", "p17_split_case") and e["interface"] in lubrication.PORT_PARAMS), None)
        if fit is None or wall is None:
            continue
        fv = _values(fit)
        if lubrication.fitting_row(fv) is None:
            out.append(_check(f"{m['id']}:thread_hole_size", "assembly", "fail", f"{fit['name']}: no table row for thread {fv.get('thread')}", fit["id"]))
            continue
        wv = _values(wall[1])
        if fam(wall[1]) == "p17_split_case":
            from .reducers import OIL_PORTS
            wv = OIL_PORTS if wv["half"] == "base" else {"thickness_mm": 0}
        problems, msg = lubrication.port_problems(fv, wv, wall[0]["interface"])
        out.append(_check(f"{m['id']}:thread_hole_size", "assembly", "fail" if problems else "pass", msg + ("; " + "; ".join(problems) if problems else ""), fit["id"]))
    return out


def _pin_checks(job, parts, inst) -> tuple[set[frozenset], list[dict[str, Any]]]:
    """Every GB/T 117 taper pin copy must sit on the axis of a pin hole in at least two parts (the parts it
    locates) and reach into each; pin and holes share the diameter d. A taper pin bears in its reamed 1:50
    hole by design (the hole is drawn straight at d), so those pairs skip interference."""
    from build123d import Location

    def at(loc, p):
        return (loc * Location(tuple(p))).position

    pins = [pl for pl in job.placed if parts[pl.part_id]["kind"] == "standard" and parts[pl.part_id]["standard"]["standard"] == "GB/T 117"]
    if not pins:
        return set(), []
    holed = [(pl, h) for pl in job.placed if parts[pl.part_id]["kind"] == "custom"
             for h in hole_frames(parts[pl.part_id]["family"], _values(parts[pl.part_id])).get("pin_holes", [])]
    pairs, out = set(), []
    for pin in pins:
        v = _values(parts[pin.part_id])
        o = at(pin.loc, (0, 0, 0))
        z = at(pin.loc, (0, 0, 1)) - o
        hit, problems = [], []
        for pl, h in holed:
            ho, hz = at(pl.loc, h.pos), at(pl.loc, h.dir) - at(pl.loc, (0, 0, 0))
            if abs(abs(z.dot(hz)) - 1) > 1e-6 or (ho - o).cross(z).length > 0.01:
                continue
            hit.append(pl)
            hv = _values(parts[pl.part_id])
            if abs(float(hv["pin_diameter_mm"]) - float(v["diameter_mm"])) > 1e-6:
                problems.append(f"{pl.node} pin hole Ø{S.fmt(float(hv['pin_diameter_mm']))} != pin d {S.fmt(float(v['diameter_mm']))}")
            span = sorted(((ho - o).dot(z), (ho + hz * h.depth - o).dot(z)))
            if span[1] <= 0 or span[0] >= float(v["length_mm"]):
                problems.append(f"pin does not reach into {pl.node}")
            pairs.add(frozenset((pin.instance_id, pl.instance_id)))
        if len({pl.node for pl in hit}) < 2:
            problems.append(f"on the axis of {len(hit)} pin hole(s); it must locate two parts")
        msg = f"GB/T 117 {S.fmt(float(v['diameter_mm']))}x{S.fmt(float(v['length_mm']))} on the common axis of the pin holes in " + ", ".join(pl.node for pl in hit)
        out.append(_check(f"{pin.node}:pin_holes_coaxial", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else msg, pin.part_id))
    return pairs, out


def _through_bolt_checks(design: dict[str, Any], parts: dict[str, Any], inst: dict[str, Any]) -> list[dict[str, Any]]:
    """Recompute through-bolt length from the design: clamp + washers + nut + 2P, independent of
    the analysis' derived min_length_mm."""
    mates = [m for m in design["assembly"]["mates"] if m["type"] in ("fastened", "coaxial")]

    def kind(iid: str) -> str | None:
        p = parts[inst[iid]["partId"]]
        return S.table()["standards"][p["standard"]["standard"]]["kind"] if p["kind"] == "standard" else None

    def partners(iid: str) -> list[tuple[str, str]]:
        out = []
        for m in mates:
            for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
                if end["instanceId"] == iid:
                    out.append((other["instanceId"], other["interface"]))
        return out

    out = []
    for sid in inst:
        if kind(sid) != "screw":
            continue
        direct = [o for o, _ in partners(sid)]
        holes = {(o, i) for o, i in partners(sid) if parts[inst[o]["partId"]]["kind"] == "custom"}
        nuts = [o for o in direct if kind(o) == "nut"]
        washers = [o for o in direct if kind(o) == "washer"]
        for o in [x for x in inst if kind(x) in ("nut", "washer")]:
            theirs = {(h, i) for h, i in partners(o) if parts[inst[h]["partId"]]["kind"] == "custom"}
            if o in direct:
                holes |= theirs
            elif theirs & holes:
                (nuts if kind(o) == "nut" else washers).append(o)
        if not nuts:
            continue
        sv = _values(parts[inst[sid]["partId"]])
        clamp = 0.0
        for h, iface in holes:
            hp = parts[inst[h]["partId"]]
            if iface not in FAMILIES[hp["family"]].hole_interfaces:
                continue
            hv = _values(hp)
            hs = hole_sets(hp["family"], hv).get(iface)
            if hs:
                clamp += 0.0 if hs.type == "tapped" else hs.depth - hs.seat
                continue
            tp = FAMILIES[hp["family"]].thickness_param
            clamp += float(hv.get(tp) or 0) if tp else 0.0
            if hv.get("hole_type") == "counterbore":
                clamp -= float(hv.get("counterbore_depth_mm") or 0)
        washer_h = sum(float(_values(parts[inst[w]["partId"]]).get("thickness_mm") or 0) for w in set(washers))
        nut_m = float(_values(parts[inst[nuts[0]]["partId"]]).get("thickness_mm") or 0)
        pitch = float(sv.get("pitch_mm") or 0)
        need = clamp + washer_h + nut_m + 2 * pitch
        length = float(sv.get("length_mm") or 0)
        des = parts[inst[sid]["partId"]]["standard"]["designation"]
        rule = f"clamp {S.fmt(clamp)} + washers {S.fmt(washer_h)} + nut {S.fmt(nut_m)} + 2P {S.fmt(2 * pitch)} = {S.fmt(need)} mm"
        ok = length >= need - 1e-6
        out.append(_check(f"{sid}:through_bolt", "assembly", "pass" if ok else "fail",
                          f"{des} through bolt {'fits' if ok else 'too short'}: {S.fmt(length)} mm vs {rule}", inst[sid]["partId"]))
    return out


def _lead_screw_checks(design, parts, inst) -> tuple[set[frozenset], list[dict[str, Any]]]:
    """Per coaxial mate of a trapezoidal screw: with its nut, the same GB/T 5796 thread, the nut on the
    threaded length, the helix phase (mate angle against offset) and the nut's travel against stroke_mm.
    The pair's flanks touch and OCC booleans on helical faces are unreliable, so the pair skips the
    interference check. At a journal
    (end_a / end_b) in a bearing unit, the journal against the unit's bore."""
    from . import housings, lead_screws
    from .families import resolve_family

    pairs, out = set(), []
    for m in design["assembly"]["mates"]:
        if m["type"] != "coaxial":
            continue
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        fam = {id(p): resolve_family(p.get("family") or "") if p["kind"] == "custom" else None for _, p in ends}
        screw = next(((e, p) for e, p in ends if fam[id(p)] == "trapezoidal_screw"), None)
        other = next(((e, p) for e, p in ends if screw and p is not screw[1]), None)
        if screw is None or other is None or lead_screws.thread_row(_values(screw[1])) is None:
            continue
        (se, sp), (oe, op) = screw, other
        sv, ov = _values(sp), _values(op)
        if fam[id(op)] == "trapezoidal_nut":
            pairs.add(frozenset((se["instanceId"], oe["instanceId"])))
            a, b = lead_screws.designation(sv["thread"]), lead_screws.designation(ov.get("thread"))
            out.append(_check(f"{m['id']}:thread_match", "assembly", "pass" if a == b else "fail",
                              f"screw {a} / nut {b}" + ("" if a == b else ": threads differ"), op["id"]))
            if b == a and ov.get("length_mm") is not None:
                sign = 1 if m["a"]["instanceId"] == se["instanceId"] else -1
                z = sign * float(m.get("offset") or 0)
                ang = sign * float(m.get("angle") or 0)
                origin = (lead_screws.screw_frames(sv)[se["interface"]][1][0].origin[2] + z
                          - lead_screws.nut_frames(ov)[oe["interface"]][1][0].origin[2])
                start, H = float(sv.get("journal_length_mm") or 0), float(ov["length_mm"])
                pitch = lead_screws.thread_row(sv)["P"]
                end = float(sv["length_mm"]) - start
                out.append(_check(f"{m['id']}:nut_on_thread", "assembly", "pass" if start - 1e-9 <= origin and origin + H <= end + 1e-9 else "fail",
                                  f"nut {S.fmt(origin)}..{S.fmt(origin + H)} on threaded length {S.fmt(start)}..{S.fmt(end)} mm", op["id"]))
                need = ((origin - start) / pitch * 360) % 360
                miss = (need - ang) % 360
                out.append(_check(f"{m['id']}:thread_phase", "assembly", "pass" if min(miss, 360 - miss) < 0.5 else "fail",
                                  f"nut {S.fmt(origin - start)} mm from the thread start needs mate angle {S.fmt(round(need, 3))}° (mod 360) to engage; "
                                  f"got {S.fmt(ang)}°", op["id"]))
            if sv.get("stroke_mm") is not None and ov.get("length_mm") is not None:
                travel = lead_screws._thread_length(sv) - float(ov["length_mm"])
                stroke = float(sv["stroke_mm"])
                out.append(_check(f"{m['id']}:stroke_reachable", "assembly", "pass" if stroke <= travel + 1e-9 else "fail",
                                  f"stroke {S.fmt(stroke)} <= nut travel {S.fmt(travel)} mm (threaded length {S.fmt(lead_screws._thread_length(sv))} - nut {S.fmt(float(ov['length_mm']))})", sp["id"]))
        elif se["interface"] in ("end_a", "end_b") and fam[id(op)] == "bearing_unit" and housings.unit_row(ov):
            bore = housings.unit_row(ov)["d"]
            journal = sv.get("journal_diameter_mm")
            ok = journal is not None and abs(float(journal) - bore) < 1e-9
            out.append(_check(f"{m['id']}:coaxial", "assembly", "pass" if ok else "fail",
                              f"journal Ø{S.fmt(float(journal)) if journal is not None else 'none'} in {housings.unit_row(ov)['designation']} bore Ø{S.fmt(bore)}"
                              + ("" if ok else ": the journal must equal the insert bearing bore"), sp["id"]))
    return pairs, out


def _linear_guide_checks(job, parts, inst):
    from build123d import Location

    out = []
    rails = [p for p in job.placed if parts[p.part_id].get("family") == "linear_rail"]
    for a, b in combinations(rails, 2):
        relative = a.loc.inverse() * b.loc
        origin = relative.position
        direction = (relative * Location((0, 1, 0))).position - origin
        normal = (relative * Location((0, 0, 1))).position - origin
        parallel = abs(abs(direction.Y) - 1) < 1e-6 and abs(normal.Z - 1) < 1e-6 and abs(origin.Z) < 1e-6
        out.append(_check(f"{a.node}:{b.node}:rails_parallel", "assembly", "pass" if parallel else "fail",
                          "Rail axes must be parallel and mounting planes coplanar"))
    for mate in job.design["assembly"]["mates"]:
        ends = [(mate[e], parts[inst[mate[e]["instanceId"]]["partId"]]) for e in ("a", "b")]
        rail = next(((e, p) for e, p in ends if p.get("family") == "linear_rail"), None)
        carriage = next(((e, p) for e, p in ends if p.get("family") == "linear_carriage"), None)
        if not rail or not carriage:
            continue
        re, rp = rail
        ce, cp = carriage
        rv, cv = _values(rp), _values(cp)
        matching = rv["designation"] == cv["designation"] and rv["rail_height_mm"] == cv["rail_height_mm"]
        out.append(_check(f"{mate['id']}:guide_match", "assembly", "pass" if matching else "fail",
                          "Rail and carriage require the same size and rail height", cp["id"]))
        rplace = next(p for p in rails if p.instance_id == re["instanceId"])
        for placed in (p for p in job.placed if p.instance_id == ce["instanceId"]):
            loc = rplace.loc.inverse() * placed.loc
            direction = (loc * Location((0, 1, 0))).position - loc.position
            normal = (loc * Location((0, 0, 1))).position - loc.position
            aligned = abs(loc.position.X) < 1e-6 and abs(loc.position.Z) < 1e-6 and abs(abs(direction.Y) - 1) < 1e-6 and abs(normal.Z - 1) < 1e-6
            reaches = abs(loc.position.Y) + float(cv["carriage_length_mm"]) / 2 <= float(rv["length_mm"]) / 2 + 1e-6
            out.append(_check(f"{mate['id']}:{placed.copy}:carriage_on_rail", "assembly", "pass" if aligned and reaches else "fail",
                              "Carriage must align with the rail and remain within its ends", cp["id"]))
    return out


def _ball_screw_checks(job, parts, inst) -> list[dict[str, Any]]:
    """Per coaxial mate of a ball screw: with its ball nut, the same d0 x Ph0, the nut on the grooved length
    and stroke against the nut travel; at fixed_end, a GB/T 292 bearing_pair face to face (DF) whose bore is
    the fixed journal d and which fits its length L1; at support_end, the GB/T 276 bearing table 13-1-30
    recommends for the support journal."""
    from . import arrangements, ball_screws
    from .families import resolve_family
    from build123d import Location

    out = []
    for m in job.design["assembly"]["mates"]:
        if m["type"] != "coaxial":
            continue
        ends = [(m[e], parts[inst[m[e]["instanceId"]]["partId"]]) for e in ("a", "b") if m[e]["instanceId"] in inst]
        fam = {id(p): resolve_family(p.get("family") or "") if p["kind"] == "custom" else None for _, p in ends}
        screw = next(((e, p) for e, p in ends if fam[id(p)] == "ball_screw"), None)
        other = next(((e, p) for e, p in ends if screw and p is not screw[1]), None)
        if screw is None or other is None or not ball_screws._screw_ok(_values(screw[1])):
            continue
        (se, sp), (oe, op) = screw, other
        sv, ov = _values(sp), _values(op)
        lay = ball_screws.layout(sv)
        if fam[id(op)] == "ball_nut" and ball_screws._nut_ok(ov):
            same = ball_screws.parse(sv) == ball_screws.parse(ov)
            out.append(_check(f"{m['id']}:nut_match", "assembly", "pass" if same else "fail",
                              f"screw {lay['d0']:g}x{lay['lead']:g} / nut {ov['designation']}" + ("" if same else ": d0 or lead differ"), op["id"]))
            H = float(ov["length_mm"])
            screw_place = next(p for p in job.placed if p.instance_id == se["instanceId"])
            for placed in (p for p in job.placed if p.instance_id == oe["instanceId"]):
                relative = screw_place.loc.inverse() * placed.loc
                z0, z1 = sorted((relative * Location((0, 0, z))).position.Z for z in (0, H))
                on = lay["z_groove"] - 1e-9 <= z0 and z1 <= lay["z_support"] + 1e-9
                suffix = f":{placed.copy}" if inst[oe["instanceId"]].get("qty", 1) > 1 else ""
                out.append(_check(f"{m['id']}:nut_on_thread{suffix}", "assembly", "pass" if on else "fail",
                                  f"nut {S.fmt(z0)}..{S.fmt(z1)} on grooved length {S.fmt(lay['z_groove'])}..{S.fmt(lay['z_support'])} mm", op["id"]))
            if sv.get("stroke_mm") is not None:
                travel = float(sv["thread_length_mm"]) - H
                out.append(_check(f"{m['id']}:stroke_reachable", "assembly", "pass" if float(sv["stroke_mm"]) <= travel + 1e-9 else "fail",
                                  f"stroke {S.fmt(float(sv['stroke_mm']))} <= nut travel {S.fmt(travel)} mm (grooved length {S.fmt(float(sv['thread_length_mm']))} - nut {S.fmt(H)})", sp["id"]))
        elif se["interface"] == "fixed_end" and fam[id(op)] == "bearing_pair" and arrangements.bearing_row(ov):
            std, r = arrangements.bearing_row(ov)
            f = lay["fixed"]
            width = 2 * (r["T"] if std == "GB/T 297" else r["B"]) + float(ov.get("spacer_mm") or 0)
            problems = []
            if std != "GB/T 292":
                problems.append(f"{r['designation']} is not an angular contact ball bearing (GB/T 292)")
            if abs(r["d"] - f["d"]) > 1e-9:
                problems.append(f"bore {r['d']:g} != fixed journal d {f['d']:g}")
            if ov.get("arrangement", "back_to_back") != "face_to_face":
                problems.append(f"arrangement {ov.get('arrangement', 'back_to_back')} is not DF (face_to_face, table 13-1-27)")
            if width > f["L1"] + 1e-9:
                problems.append(f"pair width {S.fmt(width)} > journal L1 {S.fmt(f['L1'])}")
            out.append(_check(f"{m['id']}:fixed_end", "assembly", "fail" if problems else "pass", "; ".join(problems) if problems else
                              f"{r['designation']} DF pair on fixed journal Ø{S.fmt(f['d'])} x {S.fmt(f['L1'])} ({f['designation']}, JB/T 3162), width {S.fmt(width)}; "
                              "GB/T 292 stands in for the JB/T 8564 60° thrust bearings the handbook recommends", sp["id"]))
        elif se["interface"] == "support_end" and op["kind"] == "standard" and op["standard"]["standard"] in ("GB/T 276", "ISO 15"):
            want = lay["support"]["designation"]
            got = op["standard"]["designation"].replace("-2Z", "").replace(" ", "")
            out.append(_check(f"{m['id']}:support_end", "assembly", "pass" if got == want else "fail",
                              f"support bearing {got} on journal Ø{S.fmt(lay['support']['journal_d'])}; table 13-1-30 recommends {want}-2Z", sp["id"]))
    return out
