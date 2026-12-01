"""Synchronous belt drives: pulley diameters agree with the handbook's printed tables 14-1-59/60,
widths come from table 14-1-61, and a belt on two pulleys sits in the grooves without interference."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "aluminium",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def single(part):
    return {"name": "p", "assembly": {"id": "asm", "name": "p", "instances": [{"id": "p", "partId": "p", "qty": 1}], "mates": []}, "parts": [part]}


def params(r, i=0):
    return {p["name"]: p["value"] for p in r["design"]["parts"][i]["params"]}


@pytest.mark.parametrize("t, z, d, d0", [("MXL", 10, 6.47, 5.96), ("XL", 20, 32.34, 31.83), ("L", 30, 90.96, 90.20),
                                         ("H", 60, 242.55, 241.18), ("XXH", 18, 181.91, 178.86), ("3M", 10, 9.55, 8.79)])
def test_pulley_diameters_match_the_printed_tables(t, z, d, d0):
    p = params(analyze(single(custom("p", "timing_pulley", belt_type=t, teeth=z))))
    # the handbook prints d0 as round(d, 2) - round(2 delta, 2), so it can differ by 0.01
    assert p["pitch_diameter_mm"] == pytest.approx(d, abs=0.005) and p["outer_diameter_mm"] == pytest.approx(d0, abs=0.011)


def test_width_and_type_outside_the_standard_are_conflicts():
    for kw, param in ((dict(belt_type="5M", teeth=20, belt_width_mm=16), "belt_width_mm"), (dict(belt_type="6M", teeth=20), "belt_type")):
        assert any(g["param"] == param and g["required"] for g in analyze(single(custom("p", "timing_pulley", **kw)))["gaps"])
    assert params(analyze(single(custom("p", "timing_pulley", belt_type="5M", teeth=20, belt_width_mm=15))))["pulley_width_mm"] == 20


def drive(t, z1, z2, a, w, angle):
    m = lambda i, x, y, kind, **kw: {"id": f"m{i}", "a": {"instanceId": x, "interface": "axis"}, "b": {"instanceId": y, "interface": "axis"}, "type": kind, **kw}  # noqa: E731
    return {"name": "t", "assembly": {"id": "asm", "name": "t", "instances": [{"id": x, "partId": x, "qty": 1} for x in ("p1", "p2", "b")],
                                      "mates": [m(0, "p1", "p2", "belt", offset=a, angle=angle), m(1, "p1", "b", "coaxial")]},
            "parts": [custom("p1", "timing_pulley", belt_type=t, teeth=z1, belt_width_mm=w, bore_diameter_mm=8),
                      custom("p2", "timing_pulley", belt_type=t, teeth=z2, belt_width_mm=w, bore_diameter_mm=12),
                      custom("b", "timing_belt", belt_type=t, drive_teeth=z1, driven_teeth=z2, centre_distance_mm=a, direction_deg=angle, belt_width_mm=w)]}


def test_htd_drive_at_an_angle_sits_in_the_grooves():
    d = drive("5M", 20, 40, 150, 15, 30)
    assert params(analyze(d), 2)["belt_teeth"] == pytest.approx(90.34, abs=0.01)
    checks = {c["id"]: c for c in check(build(d)["jobId"])}
    assert checks["assembly:interference"]["status"] == "pass", checks["assembly:interference"]["message"]
    assert checks["m0:belt"]["status"] == "warn"  # 90.34 teeth: not a whole belt


def test_too_short_a_centre_distance_fails():
    assert {c["id"]: c for c in check(build(drive("XL", 15, 30, 40, 9.5, 0))["jobId"])}["m0:belt"]["status"] == "fail"
