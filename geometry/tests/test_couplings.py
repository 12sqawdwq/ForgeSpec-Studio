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


def bolted_gy4(bolt_standard="GB/T 27"):
    d = single(custom("c", "flange_coupling", bore_diameter_mm=30))
    d["parts"] += [{"id": "bolt", "name": "bolt", "kind": "standard", "standard": {"standard": bolt_standard, "designation": "M8"}, "params": []},
                   {"id": "nut", "name": "nut", "kind": "standard", "standard": {"standard": "ISO 4032", "designation": "M8"}, "params": []}]
    d["assembly"]["instances"] += [{"id": "bolts", "partId": "bolt", "qty": 6}, {"id": "nuts", "partId": "nut", "qty": 6}]
    d["assembly"]["mates"] += [{"id": "mb", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "c", "interface": "bolt_holes"}, "type": "fastened"},
                               {"id": "mn", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "nuts", "interface": "thread"}, "type": "fastened"}]
    return d


def test_gy4_takes_fitted_bolts_in_reamed_holes_and_keyed_bores():
    p = looked_up(analyze(single(custom("c", "flange_coupling", bore_diameter_mm=30))))
    # GB/T 1095 for d 22-30: 8x7 key, hub depth t2 3.3; GB/T 27 M8 shank ds 9 (d >= 0.06 x D 105 = 6.3, shear 15 MPa at Tn 224 N·m)
    assert [p[k][0] for k in ("keyway_width_mm", "keyway_depth_mm", "bolt_size", "bolt_hole_diameter_mm", "bolt_circle_diameter_mm")] == [8, 3.3, "M8", 9, 80]
    r = analyze(bolted_gy4())
    assert r["errors"] == [] and r["gaps"] == []
    bolt = {q["name"]: q["value"] for q in next(x for x in r["design"]["parts"] if x["id"] == "bolt")["params"]}
    assert bolt["clamp_length_mm"] == 64 and bolt["length_mm"] == 75  # both flanges 2 b = 64 + nut 6.8 + 2P 2.5 = 73.3
    out = build(bolted_gy4())
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert out["ok"] and [c for c in checks.values() if c["status"] == "fail"] == []
    assert "reamed holes Ø9" in checks["mb:fit"]["message"]


def test_a_plain_bolt_in_reamed_holes_fails_the_fit_check():
    out = build(bolted_gy4("ISO 4017"))
    fit = next(c for c in check(out["jobId"]) if c["id"] == "mb:fit")
    assert fit["status"] == "fail" and "takes a GB/T 27 fitted bolt" in fit["message"]


def test_bolts_too_weak_for_the_torque_are_a_conflict():
    # GY11 (Tn 25000 N·m, D0 320): 4 x M6 would see tau = 2T / (n D0 pi/4 ds^2) ~ 1000 MPa > 640 / 2.5
    r = analyze(single(custom("c", "flange_coupling", bore_diameter_mm=160, bolt_count=4, bolt_size="M6")))
    gap = next(g for g in r["gaps"] if g["param"] == "bolt_size")
    assert gap["kind"] == "conflict" and gap["required"] and "超过许用 256 MPa" in gap["message"]
