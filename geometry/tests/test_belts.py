"""V-belt pulleys and belt drives: groove section, angle and diameter series from GB/T 10412 and table
14-1-10, and the belt drive rules of table 14-1-15 (centre distance range, wrap angle, datum length)."""

import math

import pytest

from forgespec_geo import library as L
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "cast iron",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def single(part):
    return {"name": "p", "assembly": {"id": "asm", "name": "p", "instances": [{"id": "p", "partId": "p", "qty": 1}], "mates": []}, "parts": [part]}


def params(r):
    return {p["name"]: p["value"] for p in r["design"]["parts"][0]["params"]}


def test_each_groove_series_starts_at_its_minimum_datum_diameter():
    # Two tables of the handbook agree: the smallest diameter marked in 14-1-10 is dd_min of 14-1-9.
    for g in L.rows("GB/T 10412"):
        marked = [r["dd"] for r in L.rows("GB/T 10412 diameters") if r[g["designation"]]]
        assert marked and min(marked) == g["dd_min"], g["designation"]


@pytest.mark.parametrize("kw, expected", [
    (dict(groove_type="A", datum_diameter_mm=100, grooves=2), {"outer_diameter_mm": 105.5, "face_width_mm": 33, "groove_angle_deg": 34}),
    (dict(groove_type="A", datum_diameter_mm=125), {"groove_angle_deg": 38}),  # A: 34 deg up to 118, 38 above
    (dict(groove_type="SPZ", datum_diameter_mm=112, grooves=3), {"outer_diameter_mm": 116, "face_width_mm": 38, "groove_angle_deg": 38}),
])
def test_pulley_dimensions_come_from_the_groove_table(kw, expected):
    p = params(analyze(single(custom("p", "v_belt_pulley", **kw))))
    assert {k: p[k] for k in expected} == expected


def test_a_diameter_outside_the_series_is_a_conflict_with_standard_options():
    r = analyze(single(custom("p", "v_belt_pulley", groove_type="SPA", datum_diameter_mm=80)))
    gap = next(g for g in r["gaps"] if g["param"] == "datum_diameter_mm")
    assert gap["required"] and [o["value"] for o in r["questions"][0]["options"]] == ["90", "95", "100"]


def drive(a, d2=250):
    m = lambda i, x, y, t, **kw: {"id": f"m{i}", "a": {"instanceId": x, "interface": "axis"}, "b": {"instanceId": y, "interface": "axis"}, "type": t, **kw}  # noqa: E731
    return {"name": "belt", "assembly": {"id": "asm", "name": "belt", "instances": [{"id": x, "partId": x, "qty": 1} for x in ("p1", "p2", "belt")],
                                         "mates": [m(0, "p1", "p2", "belt", offset=a, angle=30), m(1, "p1", "belt", "coaxial", angle=30)]},
            "parts": [custom("p1", "v_belt_pulley", groove_type="A", datum_diameter_mm=100, bore_diameter_mm=24),
                      custom("p2", "v_belt_pulley", groove_type="A", datum_diameter_mm=d2, bore_diameter_mm=32),
                      custom("belt", "v_belt", belt_type="A", drive_datum_diameter_mm=100, driven_datum_diameter_mm=d2, centre_distance_mm=a)]}


def test_belt_drive_builds_clear_and_reports_length_and_wrap():
    d = drive(400)
    belt = params({"design": {"parts": [analyze(d)["design"]["parts"][2]]}})
    assert belt["datum_length_mm"] == pytest.approx(2 * 400 + math.pi * 350 / 2 + 150 ** 2 / 1600, abs=0.1)
    assert belt["wrap_angle_deg"] == pytest.approx(180 - 150 / 400 * 57.3, abs=0.1)
    checks = {c["id"]: c for c in check(build(d)["jobId"])}
    assert checks["m0:belt"]["status"] == "pass" and checks["belt:brep"]["status"] == "pass"
    assert checks["assembly:interference"]["status"] == "pass"


def test_too_short_a_centre_distance_fails_the_belt_check():
    checks = {c["id"]: c for c in check(build(drive(200))["jobId"])}
    assert checks["m0:belt"]["status"] == "fail" and "outside 0.7(dd1+dd2)" in checks["m0:belt"]["message"]
