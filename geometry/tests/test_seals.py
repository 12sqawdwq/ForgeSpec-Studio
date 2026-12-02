"""O-ring glands: groove sizes come from GB/T 3452.3, the recommended O-ring from GB/T 3452.1 agrees
with the handbook's piston table 11-5-6, and a seated O-ring passes the seal check while a wrong
section fails it."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def o_ring(pid, designation):
    return {"id": pid, "name": pid, "kind": "standard", "standard": {"standard": "GB/T 3452.1", "designation": designation}, "params": []}


def single(part):
    return {"name": "p", "assembly": {"id": "asm", "name": "p", "instances": [{"id": part["id"], "partId": part["id"], "qty": 1}], "mates": []},
            "parts": [part]}


def seated(gland, ring):
    return {"name": "s", "assembly": {"id": "asm", "name": "s",
                                      "instances": [{"id": "g", "partId": "g", "qty": 1}, {"id": "o", "partId": "o", "qty": 1}],
                                      "mates": [{"id": "m0", "a": {"instanceId": "g", "interface": "groove"},
                                                 "b": {"instanceId": "o", "interface": "axis"}, "type": "coaxial"}]},
            "parts": [gland, ring]}


def params(r):
    return {p["name"]: p["value"] for p in r["design"]["parts"][0]["params"]}


@pytest.mark.parametrize("bore, section, ring", [(43, "3.55", "36.5x3.55"), (73, "3.55", "65x3.55"), (74, "3.55", "67x3.55"),
                                                 (100, "3.55", "92.5x3.55"), (34, "2.65", "29x2.65")])
def test_piston_o_ring_matches_the_handbook_table(bore, section, ring):
    p = params(analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=bore, o_ring_section_mm=section, length_mm=30))))
    assert p["o_ring"] == ring
    assert p["groove_diameter_mm"] == pytest.approx(bore - 2 * {"3.55": 2.85, "2.65": 2.10}[section])  # d3 = d4 - 2t


def test_pneumatic_service_uses_its_own_width_and_depth():
    p = params(analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=50, o_ring_section_mm="5.3", service="pneumatic", length_mm=40))))
    assert (p["groove_width_mm"], p["groove_depth_mm"]) == (6.9, 4.5)


def test_a_section_outside_the_series_is_a_conflict():
    r = analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=50, o_ring_section_mm="3", length_mm=40)))
    assert any(g["param"] == "o_ring_section_mm" and g["required"] for g in r["gaps"])


@pytest.mark.parametrize("gland, ring, ok", [
    (custom("g", "o_ring_piston", bore_diameter_mm=43, o_ring_section_mm="3.55", length_mm=30), "36.5x3.55", True),
    (custom("g", "o_ring_rod_gland", rod_diameter_mm=25, o_ring_section_mm="3.55", length_mm=30), "25x3.55", True),
    (custom("g", "o_ring_piston", bore_diameter_mm=43, o_ring_section_mm="3.55", length_mm=30), "37.5x2.65", False),
])
def test_seated_o_ring_seal_check(gland, ring, ok):
    out = build(seated(gland, o_ring("o", ring)))
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["m0:seal"]["status"] == ("pass" if ok else "fail")
    assert checks["assembly:interference"]["status"] == "pass"  # the squeezed ring is judged by the seal check


def end_cap(**params):
    return custom("c", "seal_end_cap", **params)


def lip_cap_assembly(cap, seal):
    return {"name": "s", "assembly": {"id": "asm", "name": "s",
                                      "instances": [{"id": "c", "partId": "c", "qty": 1}, {"id": "s", "partId": "s", "qty": 1}],
                                      "mates": [{"id": "m0", "a": {"instanceId": "c", "interface": "seal_seat"},
                                                 "b": {"instanceId": "s", "interface": "axis"}, "type": "coaxial"}]},
            "parts": [cap, {"id": "s", "name": "s", "kind": "standard", "standard": {"standard": "GB/T 13871.1", "designation": seal}, "params": []}]}


@pytest.mark.parametrize("seal_type, d, expected", [
    # table 11-5-3 d 45; table 17-1-10 D 72 is the smallest bore with 5 mm wall round D0 60
    ("felt", 45, {"groove_outer_diameter_mm": 60, "groove_bore_mm": 46, "groove_width_mm": 7, "wall_min_mm": 15, "housing_bore_mm": 72, "bolt_circle_mm": 95}),
    # JB/ZQ 4245 25~80: R 1.5, t 4.5, n 3 -> a = nt + R = 15, bore d + 1
    ("labyrinth", 45, {"groove_radius_mm": 1.5, "groove_pitch_mm": 4.5, "labyrinth_length_mm": 15, "bore_diameter_mm": 46}),
    ("lip", 40, {"lip_seal": "40x55x8", "seat_diameter_mm": 55, "seat_depth_mm": 8.9, "housing_bore_mm": 72}),
])
def test_end_cap_seal_from_the_tables(seal_type, d, expected):
    p = params(analyze(single(end_cap(shaft_diameter_mm=d, seal_type=seal_type))))
    assert {k: p[k] for k in expected} == expected


def test_shaft_without_a_standard_lip_seal_is_a_conflict():
    r = analyze(single(end_cap(shaft_diameter_mm=41)))
    assert any(g["param"] == "shaft_diameter_mm" and g["required"] for g in r["gaps"])


@pytest.mark.parametrize("seal, ok", [("40x62x8", True), ("40x55x8", False)])
def test_lip_seal_in_its_seat(seal, ok):
    r = analyze(lip_cap_assembly(end_cap(shaft_diameter_mm=40, lip_seal="40x62x8"), seal))
    checks = {c["id"]: c for c in check(build(r["design"])["jobId"])}
    assert checks["c:seal_from_standard"]["status"] == "pass"
    assert checks["m0:seal_bore_fit"]["status"] == ("pass" if ok else "fail")
    if ok:
        assert checks["assembly:interference"]["status"] == "pass"
