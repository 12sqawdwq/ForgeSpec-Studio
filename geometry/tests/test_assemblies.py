import copy
import json
import struct
from pathlib import Path

import pytest
from build123d import Location

from forgespec_geo.analysis import analyze
from forgespec_geo.build import DATA_DIR, JOBS, build, check
from forgespec_geo.checks import run_checks

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def gaps(result, required=True):
    return sorted(g["id"] for g in result["gaps"] if g["required"] == required)


def param(result, part_id, name):
    part = next(p for p in result["design"]["parts"] if p["id"] == part_id)
    return next((p for p in part["params"] if p["name"] == name), None)


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def std(pid, standard, designation, size_source=None):
    part = {"id": pid, "name": pid, "kind": "standard", "standard": {"standard": standard, "designation": designation}, "params": []}
    if size_source:
        part["params"].append({"name": "size", "value": designation, "source": size_source})
    return part


def design(parts, instances, mates):
    return {"name": "t", "assembly": {"id": "asm", "name": "t", "instances": [{"id": i, "partId": p, "qty": q} for i, p, q in instances],
                                      "mates": [{"id": f"m{n}", "a": {"instanceId": a, "interface": ai}, "b": {"instanceId": b, "interface": bi}, "type": t, **kw}
                                                for n, (a, ai, b, bi, t, kw) in enumerate(mates)]},
            "parts": parts}


def glb_nodes(job_id):
    data = (DATA_DIR / "jobs" / job_id / "model.glb").read_bytes()
    length = struct.unpack("<I", data[12:16])[0]
    return [n.get("name") for n in json.loads(data[20 : 20 + length])["nodes"]]


@pytest.mark.parametrize("name,nodes", [
    ("turbofan", {"casing", "shaft", "fan", "hpc1", "hpc2", "combustor", "hpt1", "hpt2"}),
    ("inline4", {"block", "crank", "rods#1", "rods#4", "pistons#1", "pistons#4", "cam"}),
    ("balance_infantry", {"chassis", "motor_l", "motor_r", "wheel_l", "wheel_r", "yaw", "gimbal", "barrel"}),
    ("wheel_leg", {"body", "leg_l", "leg_r", "wheel_l", "wheel_r"}),
    # 71 parts in four subassemblies: every bolt goes through holes that line up by construction
    ("inline4_full", {"bottom/block", "bottom/caps#5", "bottom/pan_bolts#12", "top/head", "top/cams#2", "top/cover_bolts#8",
                      "train/crank", "train/flywheel", "train/sets/pin#4", "head_bolts#10"}),
])
def test_complex_assemblies_build_located_and_interference_free(name, nodes):
    d = load(name)
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    out = build(d)
    assert out["ok"], out
    assert out["notes"] == []  # every instance located by a mate, nothing laid out along +X
    not_passing = [c for c in check(out["jobId"]) if c["status"] != "pass"]
    assert not_passing == []
    assert nodes <= set(glb_nodes(out["jobId"]))
    svg = (DATA_DIR / "jobs" / out["jobId"] / "drawing.svg").read_text(encoding="utf-8")
    assert all(v in svg for v in ("主视图", "俯视图", "左视图", "等轴测图"))
    assert svg.count(" L") > 200  # hidden-line projections produced real geometry, not empty views


def test_inline4_pistons_follow_crank_phases():
    out = build(load("inline4"))
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text(encoding="utf-8"))
    z = {n["node"]: n["positionMm"][2] for n in report["nodes"] if n["instanceId"] == "pistons"}
    # crank phases 0/180/180/0 with a 40 mm throw: outer pistons sit one stroke (80 mm) above the inner ones
    assert z["pistons#1"] == pytest.approx(z["pistons#4"])
    assert z["pistons#2"] == pytest.approx(z["pistons#3"])
    assert z["pistons#1"] - z["pistons#2"] == pytest.approx(80)


def test_mate_offset_and_direction():
    d = load("turbofan")
    out = build(d)
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text(encoding="utf-8"))
    pos = {n["node"]: n["positionMm"] for n in report["nodes"]}
    assert pos["fan"][2] == pytest.approx(150 - 60)  # offset 150 along the casing axis, minus half the disk width
    # the same mate written the other way round (a = free part) places the part identically
    m = next(x for x in d["assembly"]["mates"] if x["id"] == "m_fan")
    m["a"], m["b"], m["offset"] = m["b"], m["a"], -150
    out2 = build(d)
    report2 = json.loads((DATA_DIR / "jobs" / out2["jobId"] / "report.json").read_text(encoding="utf-8"))
    assert {n["node"]: n["positionMm"] for n in report2["nodes"]}["fan"] == pytest.approx(pos["fan"])


def test_unlocated_instance_is_a_structural_error():
    d = load("balance_infantry")
    d["assembly"]["mates"] = [m for m in d["assembly"]["mates"] if m["id"] != "m_wl"]
    r = analyze(d)
    assert any("wheel_l" in e and "not located" in e for e in r["errors"])

    reducer = json.loads((FIXTURES / "p17_worm.json").read_text())
    reducer["assembly"]["mates"] = [m for m in reducer["assembly"]["mates"] if m["id"] != "wheel_key_fit"]
    assert any("coaxial: wheel_keys.seat to wheel_shaft.keys" in e for e in analyze(reducer)["errors"])


def test_fastener_qty_is_derived_from_hole_count():
    d = json.loads((FIXTURES / "mounting_block.json").read_text(encoding="utf-8"))
    d["assembly"]["instances"][1]["qty"] = 2
    d["parts"][0]["params"].append({"name": "edge_distance_mm", "value": 10, "source": "user"})
    r = analyze(d)
    assert "screw_m6:qty:conflict" not in gaps(r)
    assert next(i for i in r["design"]["assembly"]["instances"] if i["id"] == "screws")["qty"] == 4
    assert param(r, "screw_m6", "qty")["source"] == "derived"
    assert any("qty 2 replaced by 4" in w for w in r["warnings"])


def flange_with_nut(designation):
    return design(
        [custom("flange", "flange", outer_diameter_mm=60, thickness_mm=8, bore_diameter_mm=20, hole_count=4, hole_size="M3", bolt_circle_diameter_mm=40),
         std("screw", "ISO 4762", designation), std("nut", "ISO 4032", "M3")],
        [("flange", "flange", 1), ("screws", "screw", 4), ("nuts", "nut", 2)],
        # S12 shape: the screw is joined only to its nut, and the nut to the flange holes
        [("nuts", "thread", "flange", "holes", "fastened", {}), ("screws", "thread", "nuts", "thread", "fastened", {})])


def test_through_bolt_with_nut_mated_to_screw_needs_clamp_nut_and_two_pitches():
    r = analyze(flange_with_nut("M3x6"))
    gap = next(g for g in r["gaps"] if g["id"] == "screw:length_mm:conflict")
    assert gap["required"]
    assert param(r, "screw", "min_length_mm")["value"] == pytest.approx(8 + 2.4 + 1.0)  # clamp + nut m + 2P
    ok = analyze(flange_with_nut("M3"))
    assert gaps(ok) == []
    assert param(ok, "screw", "length_mm")["value"] == 12
    assert next(i for i in ok["design"]["assembly"]["instances"] if i["id"] == "nuts")["qty"] == 4  # follows the screws


def test_through_bolt_check_fails_a_short_screw_independently_of_the_analysis():
    out = build(flange_with_nut("M3"))
    assert out["ok"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["screws:through_bolt"]["status"] == "pass"
    job = JOBS[out["jobId"]]
    screw = next(p for p in job.design["parts"] if p["id"] == "screw")
    for p in screw["params"]:
        if p["name"] == "length_mm":
            p["value"] = 6
        if p["name"] == "min_length_mm":
            p["value"] = 0  # a stale analysis value must not hide the problem
    checks = {c["id"]: c for c in run_checks(job)}
    assert checks["screws:through_bolt"]["status"] == "fail"
    assert "too short" in checks["screws:through_bolt"]["message"]


def test_dimension_limits_raise_conflicts():
    d = design([custom("plate", "plate", length_mm=1_000_000, width_mm=1_000_000, thickness_mm=1)], [("plate", "plate", 1)], [])
    r = analyze(d)
    assert {"plate:length_mm:conflict", "plate:width_mm:conflict"} <= set(gaps(r))
    q = next(q for q in r["questions"] if q["gapIds"] == ["plate:length_mm:conflict"])
    assert next(o for o in q["options"] if o.get("recommended"))["value"] == "5000"
    ok = analyze(design([custom("plate", "plate", length_mm=300, width_mm=300, thickness_mm=1)], [("plate", "plate", 1)], []))
    assert gaps(ok) == []


def test_model_chosen_standard_size_is_a_default_with_an_assumption():
    r = analyze(design([std("screw", "ISO 4762", "M6x10", size_source="default")], [("screw", "screw", 1)], []))
    assert param(r, "screw", "size")["source"] == "default"
    assert param(r, "screw", "length_mm")["source"] == "default"
    assert "screw:size:assumption" in gaps(r, required=False)
    stated = analyze(design([std("screw", "ISO 4762", "M6x10")], [("screw", "screw", 1)], []))
    assert param(stated, "screw", "size")["source"] == "user" and gaps(stated, required=False) == []


def spacer_with_screw(inner):
    return design([custom("spacer", "spacer", outer_diameter_mm=12, inner_diameter_mm=inner, length_mm=15), std("screw", "ISO 4762", "M5")],
                  [("spacer", "spacer", 1), ("screw", "screw", 1)],
                  [("spacer", "bore", "screw", "head_seat", "coaxial", {})])


def test_spacer_bore_must_clear_the_screw_and_the_screw_sits_on_the_spacer():
    r = analyze(spacer_with_screw(5))
    assert "spacer:inner_diameter_mm:conflict" in gaps(r)
    d = spacer_with_screw(5.5)
    d["parts"][1]["params"].append({"name": "thread_into", "value": "steel", "source": "user"})
    out = build(d)
    assert out["ok"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass", checks["assembly:interference"]
    assert checks["m0:length"]["status"] == "pass"  # clamp 15 + 1d engagement -> M5x20


def test_copies_with_one_mate_position_are_a_structural_error():
    d = design([custom("shaft", "shaft", diameter_mm=15, length_mm=90), std("brg", "ISO 15", "6002")],
               [("shaft", "shaft", 1), ("brgs", "brg", 2)],
               [("brgs", "bore", "shaft", "axis", "coaxial", {})])
    r = analyze(d)
    assert any("'brgs' has qty 2" in e for e in r["errors"])
    d["assembly"]["instances"] = [{"id": "b1", "partId": "brg", "qty": 1}, {"id": "b2", "partId": "brg", "qty": 1}, d["assembly"]["instances"][0]]
    d["assembly"]["mates"] = [{"id": f"m{k}", "a": {"instanceId": b, "interface": "bore"}, "b": {"instanceId": "shaft", "interface": "axis"},
                               "type": "coaxial", "offset": off} for k, (b, off) in enumerate((("b1", -20), ("b2", 20)))]
    assert not analyze(d)["errors"]


def test_nut_stacks_below_a_washer_fastened_to_the_same_holes():
    d = design(
        [custom("flange", "flange", outer_diameter_mm=60, thickness_mm=8, bore_diameter_mm=20, hole_count=4, hole_size="M3", bolt_circle_diameter_mm=40),
         std("screw", "ISO 4762", "M3x16"), std("washer", "ISO 7089", "M3"), std("nut", "ISO 4032", "M3")],
        [("flange", "flange", 1), ("screws", "screw", 4), ("washers", "washer", 4), ("nuts", "nut", 4)],
        # H2 shape: the washer is fastened to the holes, the nut only to the screw
        [("screws", "thread", "flange", "holes", "fastened", {}), ("flange", "holes", "washers", "bore", "fastened", {}),
         ("screws", "thread", "nuts", "thread", "fastened", {})])
    out = build(d)
    assert out["ok"], out
    interference = next(c for c in check(out["jobId"]) if "interference" in c["id"])
    assert interference["status"] == "pass", interference["message"]


def test_nut_chained_to_a_washer_ignores_model_offsets():
    d = design(
        [custom("flange", "flange", outer_diameter_mm=60, thickness_mm=8, bore_diameter_mm=20, hole_count=4, hole_size="M3", bolt_circle_diameter_mm=40),
         std("screw", "ISO 4762", "M3x16"), std("washer", "ISO 7089", "M3"), std("nut", "ISO 4032", "M3")],
        [("flange", "flange", 1), ("screws", "screw", 4), ("washers", "washer", 4), ("nuts", "nut", 4)],
        # H2 runs: washer coaxial to the screw with a wrong offset, nut coincident to the washer
        [("screws", "thread", "flange", "holes", "fastened", {}), ("washers", "axis", "screws", "thread", "coaxial", {"offset": 30}),
         ("nuts", "axis", "washers", "axis", "coincident", {"offset": 2})])
    out = build(d)
    assert out["ok"], out
    interference = next(c for c in check(out["jobId"]) if "interference" in c["id"])
    assert interference["status"] == "pass", interference["message"]


def test_crankshaft_stays_inside_the_circle_swept_by_its_pins():
    from forgespec_geo.engine import crankshaft_gen

    # S11 run: web corners reached r = 70.4 and hit a crankcase of radius 70
    crank = crankshaft_gen({"cylinders": 4, "cylinder_spacing_mm": 92, "stroke_mm": 80, "main_diameter_mm": 50,
                            "pin_diameter_mm": 45, "web_thickness_mm": 20})
    assert max((v.X ** 2 + v.Y ** 2) ** 0.5 for v in crank.vertices()) <= 40 + 22.5 + 1e-6


def _node_positions(out):
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text(encoding="utf-8"))
    return {n["node"]: n["positionMm"] for n in report["nodes"]}


def test_subassemblies_flatten_to_the_same_placement_as_the_flat_design():
    flat = load("inline4")
    flat_pos = _node_positions(build(flat))
    d = copy.deepcopy(flat)
    top = d["assembly"]
    # crank train as a subassembly, its rod + piston pair as a nested qty-4 subassembly
    d["assemblies"] = [
        {"id": "piston_set", "name": "活塞连杆组", "instances": [{"id": "rod", "partId": "rod"}, {"id": "piston", "partId": "piston"}],
         "mates": [{"id": "m", "a": {"instanceId": "rod", "interface": "small_end"}, "b": {"instanceId": "piston", "interface": "pin"}, "type": "revolute"}],
         "ports": [{"name": "big_end", "instanceId": "rod", "interface": "big_end"}]},
        {"id": "crank_train", "name": "曲柄连杆机构", "instances": [{"id": "crank", "partId": "crank"}, {"id": "sets", "assemblyId": "piston_set", "qty": 4}],
         "mates": [{"id": "m", "a": {"instanceId": "crank", "interface": "crank_pins"}, "b": {"instanceId": "sets", "interface": "big_end"}, "type": "revolute"}],
         "ports": [{"name": "main_axis", "instanceId": "crank", "interface": "axis"}]},
    ]
    top["instances"] = [{"id": "block", "partId": "block"}, {"id": "ct", "assemblyId": "crank_train"}, {"id": "cam", "partId": "cam"}]
    top["mates"] = [
        {"id": "m_crank", "a": {"instanceId": "block", "interface": "crank_axis"}, "b": {"instanceId": "ct", "interface": "main_axis"}, "type": "revolute"},
        next(m for m in flat["assembly"]["mates"] if m["id"] == "m_cam"),
    ]
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    assert r["design"]["assemblies"][1]["instances"][1]["qty"] == 4  # the hierarchy comes back, not the flat design
    out = build(d)
    assert out["ok"] and out["notes"] == []
    pos = _node_positions(out)
    renamed = {"block": "block", "crank": "ct/crank", "cam": "cam",
               **{f"rods#{k}": f"ct/sets/rod#{k}" for k in range(1, 5)}, **{f"pistons#{k}": f"ct/sets/piston#{k}" for k in range(1, 5)}}
    assert {renamed[k] for k in flat_pos} == set(pos)
    for k, v in flat_pos.items():
        assert pos[renamed[k]] == pytest.approx(v)
    assert [c for c in check(out["jobId"]) if c["status"] != "pass"] == []
    rods = next(row for row in json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text())["bom"] if row["partId"] == "rod")
    assert rods["qty"] == 4 and rods["groups"] == ["ct/sets"]


def test_subassembly_errors_name_the_missing_port_and_definition():
    d = load("inline4")
    d["assemblies"] = [{"id": "ct", "instances": [{"id": "crank", "partId": "crank"}], "ports": [{"name": "axis", "instanceId": "crank", "interface": "axis"}]}]
    d["assembly"]["instances"] = [{"id": "block", "partId": "block"}, {"id": "ct", "assemblyId": "ct"}, {"id": "x", "assemblyId": "nope"}]
    d["assembly"]["mates"] = [{"id": "m", "a": {"instanceId": "block", "interface": "crank_axis"}, "b": {"instanceId": "ct", "interface": "main"}, "type": "revolute"}]
    errors = " | ".join(analyze(d)["errors"])
    assert "no port 'main' (ports: axis)" in errors
    assert "unknown subassembly 'nope'" in errors


def test_stack_places_bearings_and_spacer_face_to_face_on_the_shaft():
    parts = [custom("shaft", "shaft", diameter_mm=15, length_mm=120), std("brg", "ISO 15", "6002"),
             custom("sp", "spacer", outer_diameter_mm=22, inner_diameter_mm=15.5, length_mm=15)]
    d = design(parts, [("shaft", "shaft", 1), ("b1", "brg", 1), ("sp", "sp", 1), ("b2", "brg", 1)], [])
    d["assembly"]["stacks"] = [{"id": "s", "base": {"instanceId": "shaft", "interface": "axis"}, "items": ["b1", "sp", "b2"], "offset": 30}]
    r = analyze(d)
    assert r["errors"] == [], r["errors"]
    out = build(d)
    assert out["ok"] and out["notes"] == [], out
    z = {k: v[2] for k, v in _node_positions(out).items()}
    assert z["sp"] - z["b1"] == pytest.approx(9)  # 6002 width
    assert z["b2"] - z["sp"] == pytest.approx(15)
    assert [c for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_spindle_stack_with_angular_contact_pair_and_thrust_bearing():
    parts = [custom("shaft", "shaft", diameter_mm=40, length_mm=160), std("ac", "GB/T 292", "7008C"),
             std("thrust", "GB/T 301", "51208"), custom("sp", "spacer", outer_diameter_mm=50, inner_diameter_mm=40.5, length_mm=20)]
    d = design(parts, [("shaft", "shaft", 1), ("b1", "ac", 1), ("sp", "sp", 1), ("b2", "ac", 1), ("t", "thrust", 1)], [])
    d["assembly"]["stacks"] = [{"id": "s", "base": {"instanceId": "shaft", "interface": "axis"}, "items": ["b1", "sp", "b2", "t"], "offset": 20}]
    r = analyze(d)
    assert r["errors"] == [], r["errors"]
    assert param(r, "ac", "outer_diameter_mm")["value"] == 68 and param(r, "thrust", "width_mm")["value"] == 19
    out = build(d)
    assert out["ok"] and out["notes"] == [], out
    z = {k: v[2] for k, v in _node_positions(out).items()}
    assert z["sp"] - z["b1"] == pytest.approx(15) and z["t"] - z["b2"] == pytest.approx(15)  # 7008C width
    assert [c for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_sweep_moves_pistons_by_slider_crank_and_catches_a_small_crankcase():
    from forgespec_geo.build import load_job
    from forgespec_geo.kinematics import _slider_crank, place

    d = load("inline4")
    # a piston pin mated to the rod's small end (DeepSeek run E2) must follow the piston, not the crank
    d["parts"].append(custom("pin", "piston_pin", diameter_mm=19.95, length_mm=64))
    d["assembly"]["instances"].append({"id": "pins", "partId": "pin", "qty": 4})
    d["assembly"]["mates"].append({"id": "m_pins", "a": {"instanceId": "rods", "interface": "small_end"}, "b": {"instanceId": "pins", "interface": "axis"}, "type": "coaxial"})
    job = load_job(build(d)["jobId"])
    base = {(p.instance_id, p.copy): p.loc for p in job.placed}
    # piston 1 starts at TDC (pin at r + l = 40 + 140 above the crank axis)
    for angle, pin_z in ((90, (140 ** 2 - 40 ** 2) ** 0.5), (180, 140 - 40)):
        turned = copy.deepcopy(job.design)
        next(m for m in turned["assembly"]["mates"] if m["id"] == "m_crank")["angle"] = angle
        moved = {(p.instance_id, p.copy): p.loc for p in place(turned, job.shapes)[0]}
        _slider_crank(turned, base, moved)
        p0, p1 = base[("pistons", 0)].position, moved[("pistons", 0)].position
        assert p1.Z - p0.Z == pytest.approx(pin_z - 180, abs=1e-6)
        assert (p1.X, p1.Y) == pytest.approx((p0.X, p0.Y), abs=1e-6)  # still on the bore axis
        # the rod's small end stays on the piston pin (at 180° the rigid rod points the wrong way)
        small = lambda loc: (loc * Location((140, 0, 0))).position  # noqa: E731
        assert tuple(small(moved[("rods", 0)]) - small(base[("rods", 0)])) == pytest.approx(tuple(p1 - p0), abs=1e-6)
        assert tuple(moved[("pins", 0)].position - base[("pins", 0)].position) == pytest.approx(tuple(p1 - p0), abs=1e-6)

    # a crankcase smaller than the rod big-end swing (40 + 0.85 x 46 + 5 = 84.1) passes the static check only
    block = next(p for p in d["parts"] if p["id"] == "block")
    block["params"].append({"name": "crankcase_radius_mm", "value": 76, "source": "user"})
    checks = {c["id"]: c for c in check(build(d)["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass"
    assert checks["kinematics:m_crank"]["status"] == "fail" and "rods" in checks["kinematics:m_crank"]["message"]


def test_engine_caps_fill_every_saddle_and_holes_take_the_screw_size():
    # DeepSeek run E2: one bearing cap with 2 bolts, and M10 cap bolts against the block's default M8 holes
    d = load("inline4_full")
    bottom = next(a for a in d["assemblies"] if a["id"] == "bottom_end")
    for i in bottom["instances"]:
        i["qty"] = {"caps": 1, "cap_bolts": 2}.get(i["id"], i["qty"])
    next(p for p in d["parts"] if p["id"] == "cap_bolt")["standard"]["designation"] = "M10"
    # and a model guess for the pan width that disagrees with the block it bolts to
    next(p for p in d["parts"] if p["id"] == "pan")["params"].append({"name": "width_mm", "value": 180, "source": "default"})
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    qty = {i["id"]: i["qty"] for i in next(a for a in r["design"]["assemblies"] if a["id"] == "bottom_end")["instances"]}
    assert qty["caps"] == 5 and qty["cap_bolts"] == 10
    assert param(r, "block", "main_cap_bolt_size")["value"] == "M10"
    assert param(r, "cap", "main_cap_bolt_size")["value"] == "M10"
    assert param(r, "pan", "width_mm")["value"] == 210

    # a rod big end stated at the crank pin's nominal size gets a running clearance; a smaller one is asked about
    rod = next(p for p in d["parts"] if p["id"] == "rod")
    big = next(p for p in rod["params"] if p["name"] == "big_end_diameter_mm")
    big["value"] = 45
    assert param(analyze(d), "rod", "big_end_diameter_mm")["value"] == 45.5
    big["value"] = 44
    assert "rod:big_end_diameter_mm:conflict" in gaps(analyze(d))


def test_screw_longer_than_its_standard_range_asks_for_a_bigger_size():
    # DeepSeek run: aluminium block -> 2d engagement, M10 head bolts would need > 100 mm, the ISO 4762 M10 maximum
    d = load("inline4_full")
    next(p for p in d["parts"] if p["id"] == "block")["material"] = "A356 铝合金"
    next(p for p in d["parts"] if p["id"] == "head")["params"].append({"name": "height_mm", "value": 100, "source": "user"})
    bolt = next(p for p in d["parts"] if p["id"] == "head_bolt")
    bolt["standard"]["designation"] = "M10"
    r = analyze(d)
    q = next(q for q in r["questions"] if q["gapIds"] == ["head_bolt:size:conflict"])
    assert [o["value"] for o in q["options"] if o.get("recommended")] == ["M12"]
    bolt["params"] = [{"name": "size", "value": "M12", "source": "user"}]  # the answer, as the harness writes it
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    assert next(p for p in r["design"]["parts"] if p["id"] == "head_bolt")["standard"]["designation"].startswith("M12x")
    assert param(r, "block", "head_bolt_size")["value"] == "M12" and param(r, "head", "head_bolt_size")["value"] == "M12"


def test_oil_pan_clears_end_caps_with_a_thin_end_wall():
    # DeepSeek run: end_wall 20 mm put the end bearing caps through the pan's end walls
    d = load("inline4_full")
    next(p for p in d["parts"] if p["id"] == "block")["params"].append({"name": "end_wall_mm", "value": 12, "source": "user"})
    out = build(d)
    assert out["ok"], out
    assert [c["message"] for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_a_screw_length_the_model_guessed_is_derived_from_the_joint():
    # DeepSeek run: a model-picked "M8x20" kept raising length conflicts while the model tried lengths
    d = load("inline4_full")
    derived = next(p for p in analyze(d)["design"]["parts"] if p["id"] == "cap_bolt")["standard"]["designation"]
    bolt = next(p for p in d["parts"] if p["id"] == "cap_bolt")
    bolt["standard"]["designation"] = "M8x20"
    bolt["params"] = [{"name": "size", "value": "M8x20", "source": "default"}]
    r = analyze(d)
    assert gaps(r) == [] and next(p for p in r["design"]["parts"] if p["id"] == "cap_bolt")["standard"]["designation"] == derived != "M8x20"
    bolt["params"] = []  # a length the user stated is still checked
    assert "cap_bolt:length_mm:conflict" in gaps(analyze(d))


def test_an_oil_pan_mated_to_the_main_caps_mounts_on_the_block():
    # DeepSeek run: pan.top coincident to cap.top put the pan inside the block
    d = load("inline4_full")
    m = next(m for a in d["assemblies"] for m in a["mates"] if m["id"] == "m_pan")
    m["a"] = {"instanceId": "caps", "interface": "top"}
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    pan = next(m for m in r["flat"]["assembly"]["mates"] if m["id"] == "bottom/m_pan")
    assert {(pan["a"]["instanceId"], pan["a"]["interface"]), (pan["b"]["instanceId"], pan["b"]["interface"])} == {
        ("bottom/block", "bottom"), ("bottom/pan", "top")}


def test_camshafts_ignore_a_model_offset_along_the_cam_axes():
    # DeepSeek run: offset 45 on the exhaust camshaft's mate pushed it through the valve cover end wall
    d = load("inline4_full")
    next(m for a in d["assemblies"] for m in a["mates"] if m["id"] == "m_cams")["offset"] = 45
    r = analyze(d)
    assert any("m_cams" in w and "offset 45 dropped" in w for w in r["warnings"])
    out = build(r["design"])
    assert out["ok"], out
    assert [c["message"] for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_a_thick_crank_flange_grows_away_from_the_pan_end_wall():
    # DeepSeek run: a 29 mm flange (raised for M10 flywheel bolts) reached into the pan's rear end wall
    d = load("inline4_full")
    # DeepSeek run: a guessed 40 mm tail did the same with a 27 mm flange
    next(p for p in d["parts"] if p["id"] == "crank")["params"] += [{"name": "flange_thickness_mm", "value": 29, "source": "user"},
                                                                   {"name": "tail_length_mm", "value": 40, "source": "default"}]
    r = analyze(d)
    # the flange's inner face (180 + tail - 29) must clear the block end wall at 207 by 2 mm
    assert gaps(r) == [] and param(r, "crank", "tail_length_mm")["value"] == 58
    out = build(r["design"])
    assert out["ok"], out
    assert [c["message"] for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_deck_height_clears_the_piston_at_top_dead_centre():
    # DeepSeek run: stroke 86, rod 150, piston 55 puts the crown at 226 mm in a 220 mm block
    d = load("inline4_full")
    block = next(p for p in d["parts"] if p["id"] == "block")
    deck = next(p for p in block["params"] if p["name"] == "deck_height_mm")
    next(p for p in d["parts"] if p["id"] == "rod")["params"][0]["value"] = 150  # center_distance_mm
    deck["value"], deck["source"] = 220, "user"
    r = analyze(d)
    assert gaps(r) == ["block:deck_height_mm:conflict"]
    q = next(q for q in r["questions"] if q["gapIds"] == ["block:deck_height_mm:conflict"])
    # crown at 40 + 150 + 60 - 24 = 226, plus 1 mm clearance -> 230
    assert [o["value"] for o in q["options"] if o.get("recommended")] == ["230"]
    deck["source"] = "default"  # a model guess is derived instead of asked
    r = analyze(d)
    assert gaps(r) == [] and param(r, "block", "deck_height_mm")["value"] == 230


def test_piston_height_encloses_the_pin():
    # DeepSeek run: a recommended answer of 5 mm left the Ø22 pin bore outside the piston
    d = load("inline4_full")
    piston = next(p for p in d["parts"] if p["id"] == "piston")
    height = next(p for p in piston["params"] if p["name"] == "height_mm")
    height["value"] = 5
    r = analyze(d)
    assert gaps(r) == ["piston:height_mm:conflict"]
    q = next(q for q in r["questions"] if q["gapIds"] == ["piston:height_mm:conflict"])
    assert [o["value"] for o in q["options"] if o.get("recommended")] == ["50"]  # 2.5 x pin Ø20
    height["source"] = "default"
    r = analyze(d)
    assert gaps(r) == [] and param(r, "piston", "height_mm")["value"] == 50


def test_rod_and_piston_sizes_follow_the_crank_and_pin_when_left_out():
    # DeepSeek runs: the generic size estimate recommended a 5 mm piston and a 12 mm rod big end
    d = load("inline4_full")
    next(p for p in d["parts"] if p["id"] == "rod")["params"] = []
    piston = next(p for p in d["parts"] if p["id"] == "piston")
    piston["params"] = [p for p in piston["params"] if p["name"] != "height_mm"]
    r = analyze(d)
    assert gaps(r) == ["piston:height_mm:missing"]
    q = next(q for q in r["questions"] if q["gapIds"] == ["piston:height_mm:missing"])
    assert [o["value"] for o in q["options"] if o.get("recommended")] == ["60"]  # 0.7 x Ø79, rounded up to 5
    assert [param(r, "rod", n)["value"] for n in ("big_end_diameter_mm", "center_distance_mm", "small_end_diameter_mm", "thickness_mm")] == [45.5, 136, 20, 20]
    piston["params"].append({"name": "height_mm", "value": 60, "source": "user"})
    out = build(analyze(d)["design"])
    assert out["ok"], out
    assert [c["message"] for c in check(out["jobId"]) if c["status"] == "fail"] == []


def test_a_prismatic_piston_to_bore_mate_does_not_relocate_the_piston():
    # DeepSeek run: piston.axis prismatic to block.bores put every piston at the deck, inside the head
    d = load("inline4")
    flat_z = {k: v[2] for k, v in _node_positions(build(d)).items()}
    d["assembly"]["mates"].append({"id": "m_slide", "a": {"instanceId": "pistons", "interface": "axis"},
                                   "b": {"instanceId": "block", "interface": "bores"}, "type": "prismatic"})
    z = {k: v[2] for k, v in _node_positions(build(d)).items()}
    assert z == pytest.approx(flat_z)
    # a slider that nothing else locates still uses its prismatic mate
    d["assembly"]["mates"] = [m for m in d["assembly"]["mates"] if m["id"] != "m_pistons"]
    out = build(d)
    assert out["ok"] and out["notes"] == []
    assert _node_positions(out)["pistons#1"][2] == pytest.approx(230)  # piston base on the bore frame at the deck


def test_intake_and_exhaust_camshafts_take_one_cam_axis_each():
    # DeepSeek run: two camshaft instances on the head's two cam axes were each raised to qty 2 and stacked
    d = load("inline4_full")
    top = next(a for a in d["assemblies"] if a["id"] == "top_end")
    top["instances"] = [i for i in top["instances"] if i["id"] != "cams"] + [{"id": "cam_in", "partId": "cam", "qty": 1}, {"id": "cam_ex", "partId": "cam", "qty": 1}]
    top["mates"] = [m for m in top["mates"] if m["id"] != "m_cams"] + [
        {"id": f"m_{c}", "a": {"instanceId": "head", "interface": "cam_axes"}, "b": {"instanceId": c, "interface": "axis"}, "type": "revolute"} for c in ("cam_in", "cam_ex")]
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    qty = {i["id"]: i["qty"] for i in next(a for a in r["design"]["assemblies"] if a["id"] == "top_end")["instances"]}
    assert qty["cam_in"] == 1 and qty["cam_ex"] == 1
    from forgespec_geo.build import load_job

    job = load_job(build(d)["jobId"])
    y = {p.node: round(p.loc.position.Y, 3) for p in job.placed if p.node.startswith("top/cam_")}
    assert y["top/cam_in"] == -y["top/cam_ex"] != 0  # one on each cam axis
    assert job.notes == []


def test_two_spool_turbofan_stacks_place_stages_without_overlap():
    # DeepSeek run: model-computed offsets put the turbines inside the combustor and the HP spool
    parts = [
        custom("lp_shaft", "shaft", diameter_mm=120, length_mm=2200),
        custom("hp_shaft", "spacer", outer_diameter_mm=200, inner_diameter_mm=130, length_mm=900),
        custom("fan", "blade_disk", hub_diameter_mm=300, tip_diameter_mm=1200, blade_count=18, axial_width_mm=300),
        custom("lpc", "blade_disk", hub_diameter_mm=280, tip_diameter_mm=760, blade_count=24, axial_width_mm=220),
        custom("hpc", "blade_disk", hub_diameter_mm=260, tip_diameter_mm=620, blade_count=30, axial_width_mm=260),
        custom("comb", "casing", length_mm=300, inlet_diameter_mm=600, outlet_diameter_mm=560, max_diameter_mm=680),
        custom("hpt", "blade_disk", hub_diameter_mm=300, tip_diameter_mm=600, blade_count=40, axial_width_mm=160),
        custom("lpt", "blade_disk", hub_diameter_mm=300, tip_diameter_mm=700, blade_count=40, axial_width_mm=200),
    ]
    d = design(parts, [(p["id"], p["id"], 1) for p in parts], [])
    d["assembly"]["stacks"] = [
        {"id": "lp", "base": {"instanceId": "lp_shaft", "interface": "axis"}, "items": ["fan", "lpc", "hp_shaft", "lpt"], "offset": 100, "gap": 10},
        {"id": "hp", "base": {"instanceId": "hp_shaft", "interface": "axis"}, "items": ["hpc", "comb", "hpt"], "offset": 20, "gap": 10},
    ]
    r = analyze(d)
    assert r["errors"] == [] and gaps(r) == []
    assert param(r, "hpc", "bore_diameter_mm")["value"] == 200.5  # on the HP spool
    assert param(r, "lpt", "bore_diameter_mm")["value"] == 120.5  # on the LP shaft, after the spool
    out = build(d)
    assert out["ok"] and out["notes"] == []
    z = {k: v[2] for k, v in _node_positions(out).items()}
    assert z["lpt"] - z["hp_shaft"] == pytest.approx(900 + 10)  # LP turbine front face: spool length + gap
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass", checks["assembly:interference"]["message"]


def test_engine_rules_from_round_six_runs():
    d = load("inline4_full")
    parts = {p["id"]: p for p in d["parts"]}
    # a guessed bulkhead width that fills the space between throws is derived from the crank instead
    parts["block"]["params"].append({"name": "bulkhead_width_mm", "value": 80, "source": "default"})
    # cam towers left on under a cylinder head are turned off
    parts["block"]["params"] = [p for p in parts["block"]["params"] if p["name"] != "cam_towers"] + [{"name": "cam_towers", "value": "yes", "source": "default"}]
    # a stated head width that differs from the block it bolts to is asked about
    parts["head"]["params"].append({"name": "width_mm", "value": 180, "source": "user"})
    # cap bolts mated only to the caps also thread into the block
    bottom = next(a for a in d["assemblies"] if a["id"] == "bottom_end")
    bottom["mates"] = [m for m in bottom["mates"] if m["id"] != "m_cb2"]
    # a guessed crank flange thinner than the flywheel bolts thread in is raised
    parts["crank"]["params"].append({"name": "flange_thickness_mm", "value": 5, "source": "default"})
    r = analyze(d)
    assert r["errors"] == []
    # 90 spacing, throw 0.4 x 90 + 2 x 13.5 = 63 -> min(22.5, 90 - 63 - 4) = 22.5
    assert param(r, "block", "bulkhead_width_mm")["value"] == 22.5
    assert param(r, "block", "cam_towers")["value"] == "no"
    assert gaps(r) == ["head:width_mm:conflict"]
    assert param(r, "block", "main_cap_bolt_size")["value"] == "M8"  # from the cap bolts through the completed joint
    flange = param(r, "crank", "flange_thickness_mm")
    bolt = param(r, "fw_bolt", "length_mm")["value"] - param(r, "fw_bolt", "clamp_length_mm")["value"]
    assert flange["source"] == "derived" and flange["value"] >= bolt


def test_a_stack_along_a_rotor_instead_of_a_shaft_is_a_structural_error():
    # DeepSeek run: the LP stack ran along the fan's axis, so the stages overlapped the fan and the shaft
    parts = [custom("shaft", "shaft", diameter_mm=20, length_mm=200),
             custom("fan", "blade_disk", hub_diameter_mm=40, tip_diameter_mm=120, blade_count=12, axial_width_mm=30),
             custom("a", "spacer", outer_diameter_mm=30, inner_diameter_mm=21, length_mm=10)]
    d = design(parts, [("shaft", "shaft", 1), ("fan", "fan", 1), ("a", "a", 1)], [])
    d["assembly"]["mates"] = [{"id": "m", "a": {"instanceId": "shaft", "interface": "axis"}, "b": {"instanceId": "fan", "interface": "axis"}, "type": "coaxial"}]
    d["assembly"]["stacks"] = [{"id": "s", "base": {"instanceId": "fan", "interface": "axis"}, "items": ["a"]}]
    assert any("'fan' (blade_disk), which is not a shaft or casing" in e for e in analyze(d)["errors"])


def test_two_stacks_on_one_axis_are_a_structural_error():
    parts = [custom("shaft", "shaft", diameter_mm=20, length_mm=200), custom("a", "spacer", outer_diameter_mm=30, inner_diameter_mm=21, length_mm=10),
             custom("b", "spacer", outer_diameter_mm=30, inner_diameter_mm=21, length_mm=10)]
    d = design(parts, [("shaft", "shaft", 1), ("a", "a", 1), ("b", "b", 1)], [])
    d["assembly"]["stacks"] = [{"id": "s1", "base": {"instanceId": "shaft", "interface": "axis"}, "items": ["a"]},
                               {"id": "s2", "base": {"instanceId": "shaft", "interface": "axis"}, "items": ["b"], "offset": 5}]
    assert any("both run along shaft.axis" in e for e in analyze(d)["errors"])
