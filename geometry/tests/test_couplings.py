"""Flange couplings take every dimension from GB/T 5843: the size follows from the bore and torque,
a bore the standard does not list is a conflict, and shafts mated to the shaft seats sit inside."""

import json

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import DATA_DIR, build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def single(part, mates=(), extra=()):
    parts = [part, *extra]
    return {"name": "c", "assembly": {"id": "asm", "name": "c", "instances": [{"id": i, "partId": p, "qty": 1} for i, p in
                                                                             [("c", part["id"]), *[(x, y) for x, y, *_ in mates]]],
                                      "mates": [{"id": f"m{n}", "a": {"instanceId": "c", "interface": seat},
                                                 "b": {"instanceId": x, "interface": end}, "type": "coincident"}
                                                for n, (x, _, seat, end) in enumerate(mates)]},
            "parts": parts}


def looked_up(r):
    return {p["name"]: (p["value"], p["source"]) for p in r["design"]["parts"][0]["params"]}


def test_gy4_for_a_30_mm_bore_matches_the_published_table():
    p = looked_up(analyze(single(custom("c", "flange_coupling", bore_diameter_mm=30))))
    assert p["size"] == ("GY4", "standard")
    assert [p[k][0] for k in ("outer_diameter_mm", "hub_diameter_mm", "hole_length_mm", "nominal_torque_Nm")] == [105, 55, 82, 224]


def test_torque_moves_the_size_up_and_j1_shortens_the_hole():
    p = looked_up(analyze(single(custom("c", "flange_coupling", bore_diameter_mm=38, torque_Nm=500, hole_type="J1"))))
    assert p["size"][0] == "GY6" and p["nominal_torque_Nm"][0] == 900  # GY5 carries 400 N·m
    assert p["hole_length_mm"][0] == 60


def test_a_bore_outside_the_standard_is_a_conflict_with_standard_options():
    r = analyze(single(custom("c", "flange_coupling", bore_diameter_mm=31)))
    gap = next(g for g in r["gaps"] if g["param"] == "bore_diameter_mm")
    assert gap["kind"] == "conflict" and gap["required"]
    assert {o["value"] for o in r["questions"][0]["options"]} == {"30", "32", "28"}


def test_two_shafts_sit_in_the_coupling_without_interference():
    d = single(custom("c", "flange_coupling", bore_diameter_mm=30), mates=[("s1", "s", "shaft_a", "top"), ("s2", "s", "shaft_b", "bottom")],
               extra=[custom("s", "shaft", diameter_mm=30, length_mm=160)])
    assert analyze(d)["errors"] == []
    out = build(d)
    assert out["ok"] and [c for c in check(out["jobId"]) if c["status"] == "fail"] == []
    pos = {n["node"]: n["positionMm"] for n in json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text())["nodes"]}
    # GY4 Y hole L = 82, gap S = 6: shaft ends 3 mm either side of the joint face at z = 82
    assert pos["s1"][2] + 160 == pytest.approx(79) and pos["s2"][2] == pytest.approx(85)


def test_lt5_pin_bush_coupling_leaves_the_standard_gap_between_shafts():
    d = single(custom("c", "pin_bush_coupling", bore_diameter_mm=30), mates=[("s1", "s", "shaft_a", "top"), ("s2", "s", "shaft_b", "bottom")],
               extra=[custom("s", "shaft", diameter_mm=30, length_mm=160)])
    p = looked_up(analyze(d))
    assert p["size"][0] == "LT5" and [p[k][0] for k in ("outer_diameter_mm", "gap_mm", "nominal_torque_Nm")] == [130, 5, 125]
    out = build(d)
    assert out["ok"] and [c for c in check(out["jobId"]) if c["status"] == "fail"] == []
    pos = {n["node"]: n["positionMm"] for n in json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text())["nodes"]}
    assert pos["s2"][2] - (pos["s1"][2] + 160) == pytest.approx(5)  # s = 5 mm between the shaft ends


def test_lm_jaw_coupling_takes_two_bores_of_one_size():
    p = looked_up(analyze(single(custom("c", "jaw_coupling", bore_diameter_mm=24, second_bore_diameter_mm=20))))
    # the smallest size listing both is LM1 (20, 22, 24 with Y length 52, table 7-2-49); gap L0 - 2 L = 86 - 2 x 35
    assert p["size"][0] == "LM1" and p["hole_length_mm"][0] == 52 and p["gap_mm"][0] == 16 and p["nominal_torque_Nm"][0] == 25
    # 80 N·m moves it to LM3 (LM1 25, LM2 50, LM3 100)
    assert looked_up(analyze(single(custom("c", "jaw_coupling", bore_diameter_mm=24, second_bore_diameter_mm=20, torque_Nm=80))))["size"][0] == "LM3"


def test_bores_no_size_shares_are_a_conflict():
    r = analyze(single(custom("c", "jaw_coupling", bore_diameter_mm=19, second_bore_diameter_mm=15)))  # LM has no 15 mm bore
    assert any(g["param"] == "second_bore_diameter_mm" and g["required"] for g in r["gaps"])


def test_jaw_coupling_with_two_shafts_builds_clear():
    d = single(custom("c", "jaw_coupling", bore_diameter_mm=24, second_bore_diameter_mm=20), mates=[("s1", "a", "shaft_a", "top"), ("s2", "b", "shaft_b", "bottom")],
               extra=[custom("a", "shaft", diameter_mm=24, length_mm=120), custom("b", "shaft", diameter_mm=20, length_mm=120)])
    out = build(d)
    assert out["ok"] and [c for c in check(out["jobId"]) if c["status"] == "fail"] == []
