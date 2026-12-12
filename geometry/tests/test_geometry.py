import copy
import json
import re
import struct
from pathlib import Path

import pytest
from build123d import Location

from forgespec_geo import standards as S
from forgespec_geo.analysis import analyze
from forgespec_geo.build import DATA_DIR, JOBS, build, check
from forgespec_geo.checks import run_checks

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "mounting_block.json").read_text(encoding="utf-8"))


def block(**user):
    d = copy.deepcopy(FIXTURE)
    for key, value in user.items():
        pid = "screw_m6" if key in ("thread_into", "length_mm") else "block_part"
        part = next(p for p in d["parts"] if p["id"] == pid)
        part["params"] = [p for p in part["params"] if p["name"] != key] + [{"name": key, "value": value, "source": "user"}]
    return d


def param(result, part_id, name):
    part = next(p for p in result["design"]["parts"] if p["id"] == part_id)
    return next((p for p in part["params"] if p["name"] == name), None)


def required_gaps(result):
    return sorted(g["id"] for g in result["gaps"] if g["required"])


def glb_nodes(path):
    data = Path(path).read_bytes()
    length = struct.unpack("<I", data[12:16])[0]
    return [n.get("name") for n in json.loads(data[20 : 20 + length])["nodes"]]


def test_mounting_block_derives_iso_params_and_two_required_gaps():
    r = analyze(FIXTURE)
    assert r["errors"] == []
    assert param(r, "block_part", "clearance_diameter_mm")["value"] == 6.6
    assert param(r, "block_part", "clearance_diameter_mm")["source"] == "derived"
    assert param(r, "block_part", "counterbore_diameter_mm")["value"] == 11
    assert param(r, "block_part", "counterbore_depth_mm")["value"] == 6.5
    assert required_gaps(r) == ["block_part:edge_distance_mm:missing", "screw_m6:thread_into:missing"]
    questions = {q["gapIds"][0]: q for q in r["questions"]}
    rec = lambda q: next(o for o in q["options"] if o.get("recommended"))  # noqa: E731
    assert rec(questions["block_part:edge_distance_mm:missing"])["value"] == "10"
    steel = rec(questions["screw_m6:thread_into:missing"])
    assert steel["value"] == "steel" and "M6x20" in steel["label"]
    assert not r["ready"]


def test_answers_clear_gaps_and_derive_screw_length():
    r = analyze(block(edge_distance_mm="10", thread_into="steel"))
    assert required_gaps(r) == []
    length = param(r, "screw_m6", "length_mm")
    assert length["value"] == 20 and length["source"] == "derived"
    screw = next(p for p in r["design"]["parts"] if p["id"] == "screw_m6")
    assert screw["standard"]["designation"] == "M6x20"
    # aluminium needs 2d engagement: 13.5 + 12 = 25.5 -> next preferred length 30
    alu = analyze(block(edge_distance_mm="10", thread_into="aluminum"))
    assert param(alu, "screw_m6", "length_mm")["value"] == 30
    # re-analyzing the normalized design keeps the length derived, and follows a changed answer
    again = analyze(r["design"])
    assert param(again, "screw_m6", "length_mm")["source"] == "derived"
    for p in next(p for p in again["design"]["parts"] if p["id"] == "screw_m6")["params"]:
        if p["name"] == "thread_into":
            p["value"] = "aluminum"
    assert param(analyze(again["design"]), "screw_m6", "length_mm")["value"] == 30


def test_non_numeric_dimension_is_a_conflict_not_a_crash():
    # A composite answer such as "300x300" once reached length_mm and crashed the edge-distance options.
    d = copy.deepcopy(FIXTURE)
    part = next(p for p in d["parts"] if p["id"] == "block_part")
    next(p for p in part["params"] if p["name"] == "length_mm")["value"] = "300x300"
    result = analyze(d)
    gap = next(g for g in result["gaps"] if g["param"] == "length_mm")
    assert gap["kind"] == "conflict" and gap["required"]
    assert param(result, "block_part", "length_mm")["value"] == "300x300"
    assert any(g["param"] == "edge_distance_mm" and g["kind"] == "missing" for g in result["gaps"])


def test_corner_holes_that_cannot_fit_ask_for_a_bigger_part_not_an_edge_distance():
    # 20 x 20 with four M6 counterbores (Ø11) has no feasible edge distance; asking for one looped forever.
    def sized(side):
        d = block(thread_into="steel")
        part = next(p for p in d["parts"] if p["id"] == "block_part")
        for p in part["params"]:
            if p["name"] in ("length_mm", "width_mm"):
                p["value"] = side
        return analyze(d)

    r = sized(20)
    gaps = {g["id"] for g in r["gaps"] if g["required"]}
    assert {"block_part:length_mm:conflict", "block_part:width_mm:conflict"} <= gaps
    assert not any(g.startswith("block_part:edge_distance_mm") for g in gaps)
    q = next(q for q in r["questions"] if q["gapIds"] == ["block_part:length_mm:conflict"])
    rec = float(next(o["value"] for o in q["options"] if o.get("recommended")))
    again = sized(rec)
    assert not any(g["param"] in ("length_mm", "width_mm") for g in again["gaps"] if g["required"])
    assert any(g["param"] == "edge_distance_mm" for g in again["gaps"] if g["required"])


def test_edge_distance_options_stay_inside_the_feasible_range():
    r = analyze(block(length_mm=36, width_mm=30))  # M6 counterbore Ø11, wall 1.5
    q = next(q for q in r["questions"] if q["gapIds"] == ["block_part:edge_distance_mm:missing"])
    values = [float(o["value"]) for o in q["options"]]
    assert values and all(7 <= v <= (30 - 11 - 1.5) / 2 for v in values)
    assert sum(1 for o in q["options"] if o.get("recommended")) == 1


def test_every_required_dimension_question_offers_a_recommended_option():
    d = copy.deepcopy(FIXTURE)
    part = next(p for p in d["parts"] if p["id"] == "block_part")
    part["params"] = [p for p in part["params"] if p["name"] not in ("length_mm", "width_mm", "height_mm")]
    r = analyze(d)
    asked = [q for q in r["questions"] if any(g.split(":")[0] == "block_part" and g.split(":")[1] in ("length_mm", "width_mm", "height_mm") for g in q["gapIds"])]
    assert len(asked) == 3
    for q in asked:
        assert len(q["options"]) >= 2 and sum(1 for o in q["options"] if o.get("recommended")) == 1


def test_edge_distance_too_small_for_counterbore_is_a_conflict():
    r = analyze(block(edge_distance_mm=6, thread_into="steel"))
    assert required_gaps(r) == ["block_part:edge_distance_mm:conflict"]
    # 6 mm passes for plain M6 clearance holes (6.6 / 2 + 1.5 = 4.8)
    ok = analyze(block(edge_distance_mm=6, thread_into="steel", hole_type="clearance"))
    assert "block_part:edge_distance_mm:conflict" not in required_gaps(ok)


def test_screw_shorter_than_clamp_plus_engagement_is_a_conflict():
    r = analyze(block(edge_distance_mm=10, thread_into="steel", length_mm=16))
    gaps = {g["id"]: g for g in r["gaps"]}
    assert "screw_m6:length_mm:conflict" in gaps and gaps["screw_m6:length_mm:conflict"]["required"]
    q = next(q for q in r["questions"] if q["gapIds"] == ["screw_m6:length_mm:conflict"])
    assert next(o for o in q["options"] if o.get("recommended"))["value"] == "20"
    short = analyze(block(edge_distance_mm=10, thread_into="steel", length_mm=12))
    assert "小于夹紧长度" in next(g["message"] for g in short["gaps"] if g["id"] == "screw_m6:length_mm:conflict")


def test_standard_bolt_has_no_gaps_and_dimensions_come_from_table():
    design = {
        "name": "bolt",
        "assembly": {"id": "asm", "name": "bolt", "instances": [{"id": "bolt", "partId": "bolt_part", "qty": 1}], "mates": []},
        "parts": [{
            "id": "bolt_part", "name": "六角头螺栓", "kind": "standard", "family": "hex_head_bolt",
            "standard": {"standard": "GB/T 5783", "designation": "M10x50", "attributes": {"grade": "8.8"}},
            "interfaces": [], "params": [{"name": "head_height_mm", "value": 99, "source": "user"}],
        }],
    }
    r = analyze(design)
    assert r["ready"] and required_gaps(r) == []
    assert param(r, "bolt_part", "head_height_mm") == {"name": "head_height_mm", "label": "头部高度", "value": 6.4, "unit": "mm", "source": "standard", "rule": "ISO 4017 M10", "required": False}
    assert param(r, "bolt_part", "width_across_flats_mm")["value"] == 16
    assert r["design"]["parts"][0]["standard"]["standard"] == "ISO 4017"
    assert any("ignored head_height_mm" in w for w in r["warnings"])


def test_unknown_size_and_family_are_reported():
    d = copy.deepcopy(FIXTURE)
    d["parts"][1]["standard"]["designation"] = "M7"
    assert "screw_m6:size:conflict" in required_gaps(analyze(d))
    d = copy.deepcopy(FIXTURE)
    d["parts"][0]["family"] = "gear"
    assert any("not supported" in e for e in analyze(d)["errors"])


def test_build_mounting_block_checks_pass_and_glb_nodes_follow_contract():
    out = build(block(edge_distance_mm="10", thread_into="steel"))
    assert out["ok"], out
    assert out["bboxMm"] == [100.0, 60.0, 26.5]
    checks = check(out["jobId"])
    assert [c for c in checks if c["status"] != "pass"] == []
    ids = {c["id"] for c in checks}
    assert {"assembly:interference", "m1:fit", "m1:length", "m1:count", "assembly:bom", "block_part:bbox"} <= ids
    job_dir = DATA_DIR / "jobs" / out["jobId"]
    nodes = glb_nodes(job_dir / "model.glb")
    assert {"block", "screws#1", "screws#2", "screws#3", "screws#4"} <= set(nodes)
    step = (job_dir / "model.step").read_text(errors="replace")
    assert "ISO 4762 M6x20" in step and "block_part (block)" in step
    report = json.loads((job_dir / "report.json").read_text(encoding="utf-8"))
    assert report["checks"] == checks


def test_build_refused_while_required_gaps_remain():
    out = build(FIXTURE)
    assert not out["ok"] and len(out["gaps"]) == 2


def test_interference_check_detects_overlap():
    out = build(block(edge_distance_mm="10", thread_into="steel"))
    job = JOBS[out["jobId"]]
    screw = next(p for p in job.placed if p.node == "screws#1")
    screw.shape = job.shapes[screw.part_id].moved(Location((0, 0, 15)))  # move a screw into solid material
    checks = {c["id"]: c for c in run_checks(job)}
    assert checks["assembly:interference"]["status"] == "fail"
    assert "screws#1" in checks["assembly:interference"]["message"]


@pytest.mark.parametrize(
    "family,params",
    [
        ("plate", {"length_mm": 80, "width_mm": 80, "thickness_mm": 8, "hole_pattern": "bolt_circle", "hole_count": 4, "hole_size": "M5", "bolt_circle_diameter_mm": 50}),
        ("flange", {"outer_diameter_mm": 90, "thickness_mm": 12, "bore_diameter_mm": 30, "hole_count": 6, "hole_size": "M6", "bolt_circle_diameter_mm": 65, "hub_diameter_mm": 45, "hub_height_mm": 10}),
        ("shaft", {"diameter_mm": 12, "length_mm": 80}),
        ("spacer", {"outer_diameter_mm": 20, "inner_diameter_mm": 10.5, "length_mm": 15}),
        ("bracket", {"width_mm": 40, "base_length_mm": 50, "height_mm": 60, "thickness_mm": 5, "hole_pattern": "per_leg", "hole_size": "M5", "edge_distance_mm": 10}),
    ],
)
def test_custom_families_build_and_self_check(family, params):
    d = {
        "name": family,
        "assembly": {"id": "asm", "name": family, "instances": [{"id": "p", "partId": "p", "qty": 1}], "mates": []},
        "parts": [{"id": "p", "name": family, "kind": "custom", "family": family, "material": "steel",
                   "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}],
    }
    out = build(d)
    assert out["ok"], out
    assert all(c["status"] == "pass" for c in check(out["jobId"])), check(out["jobId"])


def test_flange_bolt_circle_too_small_is_a_conflict():
    d = {
        "name": "f",
        "assembly": {"id": "asm", "name": "f", "instances": [{"id": "f", "partId": "f", "qty": 1}], "mates": []},
        "parts": [{"id": "f", "name": "flange", "kind": "custom", "family": "flange", "material": "steel",
                   "params": [{"name": k, "value": v, "source": "user"} for k, v in
                              {"outer_diameter_mm": 60, "thickness_mm": 10, "bore_diameter_mm": 30, "hole_count": 8, "hole_size": "M6", "bolt_circle_diameter_mm": 36}.items()]}],
    }
    r = analyze(d)
    assert "f:bolt_circle_diameter_mm:conflict" in required_gaps(r)


def test_shaft_through_spacer_bolted_bracket_assembly_places_without_interference():
    d = {
        "name": "mixed",
        "assembly": {"id": "asm", "name": "mixed",
                     "instances": [{"id": "base", "partId": "plate", "qty": 1}, {"id": "bolts", "partId": "bolt", "qty": 4},
                                   {"id": "nuts", "partId": "nut", "qty": 4}, {"id": "hub", "partId": "spacer", "qty": 1}],
                     "mates": [
                         {"id": "m1", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "base", "interface": "holes"}, "type": "fastened"},
                         {"id": "m2", "a": {"instanceId": "nuts", "interface": "thread"}, "b": {"instanceId": "base", "interface": "holes"}, "type": "fastened"},
                         {"id": "m3", "a": {"instanceId": "hub", "interface": "bottom"}, "b": {"instanceId": "base", "interface": "top"}, "type": "coincident"},
                     ]},
        "parts": [
            {"id": "plate", "name": "base plate", "kind": "custom", "family": "plate", "material": "steel",
             "params": [{"name": k, "value": v, "source": "user"} for k, v in
                        {"length_mm": 120, "width_mm": 80, "thickness_mm": 10, "hole_pattern": "corners", "hole_size": "M8", "edge_distance_mm": 12}.items()]},
            {"id": "bolt", "name": "bolt", "kind": "standard", "family": "hex_head_bolt", "standard": {"standard": "ISO 4017", "designation": "M8x25"}},
            {"id": "nut", "name": "nut", "kind": "standard", "family": "hex_nut", "standard": {"standard": "ISO 4032", "designation": "M8"}},
            {"id": "spacer", "name": "hub", "kind": "custom", "family": "spacer", "material": "steel",
             "params": [{"name": k, "value": v, "source": "user"} for k, v in {"outer_diameter_mm": 30, "inner_diameter_mm": 12, "length_mm": 20}.items()]},
        ],
    }
    out = build(d)
    assert out["ok"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass", checks["assembly:interference"]
    assert checks["assembly:bom"]["status"] == "pass"
    assert checks["m1:length"]["status"] == "pass"  # 25 - 10 clamp = 15 >= 8 (steel)


@pytest.mark.parametrize("standard", ["ISO 4762", "ISO 4017", "ISO 4032"])
def test_metric_threads_survive_step(standard, tmp_path):
    from build123d import GeomType, export_step, import_step
    from forgespec_geo.build import standard_shape
    from forgespec_geo.drawing_check import Part

    path = tmp_path / "part.step"
    part = standard_shape({"standard": {"standard": standard}, "params": [
        {"name": "size", "value": "M8"}, {"name": "length_mm", "value": 30}]})
    export_step(part, path)
    shape = import_step(path)
    assert shape.is_valid and len(shape.solids()) == 1
    assert shape.faces().filter_by(GeomType.CONE)
    low, high = (1, 5.5) if standard == "ISO 4032" else (-27, -12)
    probe = Part(standard, shape.wrapped)
    assert probe.pitch(0, 0, 3.7, low, high, 1.25) == pytest.approx(1.25, abs=0.002)


def test_standards_search_and_rules():
    assert S.clearance_hole("M6") == 6.6
    assert S.counterbore("M6") == (11.0, 6.5)
    assert S.pick_length("ISO 4762", "M6", 19.5) == 20
    assert S.parse_designation("M10×50") == ("M10", 50.0)
    hits = S.search("六角头螺栓 M10")
    assert hits[0]["standard"] == "ISO 4017" and list(hits[0]["sizes"]) == ["M10"]
    assert re.match(r"ISO 4762", S.search("内六角 螺钉")[0]["standard"])


def bracket_stack(plate_pattern="match"):
    plate = {"length_mm": 120, "width_mm": 80, "thickness_mm": 10, "hole_pattern": plate_pattern, "hole_size": "M6"}
    if plate_pattern == "corners":
        plate["edge_distance_mm"] = 10
    return {
        "name": "bracket on plate",
        "assembly": {"id": "asm", "name": "bracket on plate",
                     "instances": [{"id": "plate", "partId": "plate", "qty": 1}, {"id": "bracket", "partId": "bracket", "qty": 1},
                                   {"id": "bolts", "partId": "bolt", "qty": 2}, {"id": "nuts", "partId": "nut", "qty": 2}],
                     "mates": [
                         {"id": "seat", "a": {"instanceId": "bracket", "interface": "bottom"}, "b": {"instanceId": "plate", "interface": "top"}, "type": "coincident"},
                         {"id": "b1", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "bracket", "interface": "base_holes"}, "type": "fastened"},
                         {"id": "b2", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "plate", "interface": "holes"}, "type": "fastened"},
                         {"id": "n1", "a": {"instanceId": "nuts", "interface": "thread"}, "b": {"instanceId": "plate", "interface": "holes"}, "type": "fastened"},
                     ]},
        "parts": [
            {"id": "plate", "name": "base plate", "kind": "custom", "family": "plate", "material": "steel",
             "params": [{"name": k, "value": v, "source": "user"} for k, v in plate.items()]},
            {"id": "bracket", "name": "L bracket", "kind": "custom", "family": "bracket", "material": "steel",
             "params": [{"name": k, "value": v, "source": "user"} for k, v in
                        {"width_mm": 60, "base_length_mm": 50, "height_mm": 70, "thickness_mm": 6, "hole_pattern": "per_leg", "hole_size": "M6", "edge_distance_mm": 10}.items()]},
            {"id": "bolt", "name": "hex bolt", "kind": "standard", "standard": {"standard": "ISO 4017", "designation": "M6"}},
            {"id": "nut", "name": "hex nut", "kind": "standard", "standard": {"standard": "ISO 4032", "designation": "M6"}},
        ],
    }


def test_through_bolt_stack_sums_clamp_and_uses_nut_instead_of_thread_into():
    r = analyze(bracket_stack())
    assert required_gaps(r) == []
    assert param(r, "bolt", "clamp_length_mm")["value"] == 16  # bracket 6 + plate 10
    assert param(r, "bolt", "length_mm")["value"] == 25  # 16 + nut 5.2 + 2P 2 = 23.2 -> 25
    out = build(r["design"])
    assert out["ok"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert [c for c in checks.values() if c["status"] != "pass"] == []
    assert checks["b1:count"]["message"].startswith("2 screws for 2 holes")


def test_stacked_parts_with_different_hole_patterns_ask_to_match():
    r = analyze(bracket_stack("corners"))
    q = next(q for q in r["questions"] if q["gapIds"] == ["plate:hole_pattern:conflict"])
    assert next(o for o in q["options"] if o.get("recommended"))["value"] == "match"
