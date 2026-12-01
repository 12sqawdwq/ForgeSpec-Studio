"""Roller chain drives: sprocket sizes from GB/T 1243 and table 14-2-11, the drive rules of table
14-2-2, and a chain whose rollers sit in the tooth spaces without touching the teeth."""

import math

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.chains import link_count


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def single(part):
    return {"name": "p", "assembly": {"id": "asm", "name": "p", "instances": [{"id": "p", "partId": "p", "qty": 1}], "mates": []}, "parts": [part]}


def params(part):
    return {p["name"]: p["value"] for p in part["params"]}


def test_sprocket_dimensions_follow_table_14_2_11():
    p = params(analyze(single(custom("p", "sprocket", chain_number="08A", teeth=17)))["design"]["parts"][0])
    d = 12.7 / math.sin(math.pi / 17)
    assert p["pitch_diameter_mm"] == pytest.approx(d, abs=1e-3)  # 69.12 mm, the catalogue value for 08A z17
    assert p["root_diameter_mm"] == pytest.approx(d - 7.92, abs=1e-3)
    assert p["tooth_width_mm"] == pytest.approx(0.93 * 7.85, abs=1e-3)  # p <= 12.7, simplex


def test_link_count_matches_the_handbook_formula_and_f3_table():
    # z 17/34, a = 40 p: X = 25.5 + 80 + f3/40 with f3 = 7.320 from table 14-2-4
    assert link_count(12.7, 17, 34, 508) == pytest.approx(25.5 + 80 + 7.320 / 40, abs=1e-3)


@pytest.mark.parametrize("kw, param", [(dict(chain_number="09A", teeth=17), "chain_number"), (dict(chain_number="081", teeth=17, strands=2), "strands"),
                                       (dict(chain_number="08A", teeth=7), "teeth")])
def test_values_outside_the_standard_are_conflicts(kw, param):
    r = analyze(single(custom("p", "sprocket", **kw)))
    assert any(g["param"] == param and g["required"] for g in r["gaps"])


def drive(a, angle=0, strands=1):
    m = lambda i, x, ix, y, iy, t, **kw: {"id": f"m{i}", "a": {"instanceId": x, "interface": ix}, "b": {"instanceId": y, "interface": iy}, "type": t, **kw}  # noqa: E731
    return {"name": "c", "assembly": {"id": "asm", "name": "c", "instances": [{"id": x, "partId": x, "qty": 1} for x in ("s1", "s2", "ch")],
                                      "mates": [m(0, "s1", "axis", "s2", "axis", "chain", offset=a, angle=angle), m(1, "s1", "axis", "ch", "axis", "coaxial")]},
            "parts": [custom("s1", "sprocket", chain_number="08A", teeth=17, strands=strands, bore_diameter_mm=20),
                      custom("s2", "sprocket", chain_number="08A", teeth=34, strands=strands, bore_diameter_mm=30),
                      custom("ch", "roller_chain", chain_number="08A", drive_teeth=17, driven_teeth=34, centre_distance_mm=a, direction_deg=angle, strands=strands)]}


def test_duplex_drive_at_an_angle_builds_clear_of_the_teeth():
    checks = {c["id"]: c for c in check(build(drive(508, angle=25, strands=2))["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass", checks["assembly:interference"]["message"]
    assert checks["m0:chain"]["status"] == "warn" and "use 106 links" in checks["m0:chain"]["message"]


def test_short_centre_distance_and_mismatched_chain_fail_the_chain_check():
    d = drive(508)
    d["parts"][2]["params"][3]["value"] = 400  # chain drawn for another centre distance
    assert {c["id"]: c for c in check(build(d)["jobId"])}["m0:chain"]["status"] == "fail"
    assert {c["id"]: c for c in check(build(drive(100))["jobId"])}["m0:chain"]["status"] == "fail"
