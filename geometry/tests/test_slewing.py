"""Slewing bearings take every dimension from JB/T 2300 (tables 8-2-132/133); a spur pinion meshes the
ring gear, shifted out by the ring's profile shift, and values off the table are conflicts."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.slewing import problems

from test_assemblies import custom, design, gaps


def ring_and_pinion(gear):
    return design([custom("s", "slewing_bearing", raceway_diameter_mm=500, gear=gear, module_mm=5),
                   custom("p", "spur_gear", module_mm=5, teeth=17, face_width_mm=60)],
                  [("s", "s", 1), ("p", "p", 1)], [("s", "pitch", "p", "pitch", "mesh", {})])


@pytest.mark.parametrize("gear, centre", [("external", 615 / 2 + 85 / 2 + 2.5), ("internal", 370 / 2 - 85 / 2 + 2.5)])
def test_pinion_meshes_the_ring_gear_shifted_by_x_m(gear, centre):
    out = build(ring_and_pinion(gear))
    checks = check(out["jobId"])
    assert out["ok"] and [c for c in checks if c["status"] == "fail"] == []
    mesh = next(c for c in checks if c["id"] == "m0:mesh")
    assert f"centre distance {centre:g} mm" in mesh["message"]  # m z / 2 sums plus x m = 0.5 x 5


def test_rows_pass_self_checks_and_off_table_values_conflict():
    p = {x["name"]: x["value"] for x in analyze(ring_and_pinion("external"))["design"]["parts"][0]["params"]}
    # table 8-2-132, 011.30.500: 20 x M16 (Ø18) on Ø566 and Ø434, z 123, De 629
    assert [p[k] for k in ("designation", "outer_bolt_circle_mm", "inner_bolt_circle_mm", "bolt_count", "bolt_size", "teeth", "tip_diameter_mm")] == \
        ["011.30.500", 566, 434, 20, "M16", 123, 629]
    for code in ("010.30.500", "014.40.900", "133.45.2500"):
        assert problems({"designation": code}) == []
    one = lambda **v: design([custom("s", "slewing_bearing", **v)], [("s", "s", 1)], [])  # noqa: E731
    assert "s:raceway_diameter_mm:conflict" in gaps(analyze(one(raceway_diameter_mm=510)))
    assert "s:module_mm:conflict" in gaps(analyze(one(raceway_diameter_mm=500, module_mm=8)))
    assert "s:designation:conflict" in gaps(analyze(one(designation="014.50.3550")))  # misprinted De, unverified
