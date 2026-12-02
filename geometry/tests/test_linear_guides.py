"""Linear guide mounting dimensions and actual prismatic placement."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate, hole_sets
from forgespec_geo import library
from test_lead_screws import coaxial, design, gaps, part


def rail(pid="r", **extra):
    return part(pid, "linear_rail", **{"designation": "20", "length_mm": 600, "rail_height_mm": 18, **extra})


def carriage(pid="c", **extra):
    return part(pid, "linear_carriage", **{"designation": "20", "carriage_length_mm": 70, "rail_height_mm": 18, "bottom_clearance_mm": 4, **extra})


def test_standard_pitch_and_missing_user_dimensions():
    result = analyze(design([rail(hole_pitch_mm=65)]))
    assert gaps(result, "hole_pitch_mm")
    result = analyze(design([part("c", "linear_carriage", designation="20")]))
    assert all(gaps(result, k) for k in ("carriage_length_mm", "rail_height_mm", "bottom_clearance_mm"))
    holes = hole_sets("linear_rail", {"designation": "20", "length_mm": 600, "rail_height_mm": 18})["bolt_holes"]
    assert [p[0][1] for p in holes.pts] == list(range(-270, 271, 60))
    assert holes.diameter == 6 and holes.size == "M5"


@pytest.mark.parametrize("offset,passed", [(265, True), (266, False), (-265, True), (-266, False)])
def test_prismatic_travel_boundary(offset, passed):
    mate = coaxial("slide", "r", "slide", "c", "slide", offset=offset)
    mate["type"] = "prismatic"
    result = build(design([rail(), carriage()], [mate]))
    assert result["ok"], result
    checks = {c["id"]: c for c in check(result["jobId"])}
    assert checks["slide:guide_match"]["status"] == "pass"
    assert checks["slide:0:carriage_on_rail"]["status"] == ("pass" if passed else "fail")
    assert checks["assembly:interference"]["status"] == "pass"


@pytest.mark.parametrize("angle,passed", [(0, True), (15, False), (180, False)])
def test_two_rails_parallel_check(angle, passed):
    result = build(design([rail("a"), rail("b")], [coaxial("pair", "a", "transverse", "b", "transverse", offset=150, angle=angle)]))
    assert result["ok"], result
    checks = {c["id"]: c for c in check(result["jobId"])}
    assert checks["a:b:rails_parallel"]["status"] == ("pass" if passed else "fail")


def test_every_table_size_builds_single_solids_with_user_dimensions():
    for r in library.rows("JB/T 7175.3"):
        v = {"designation": r["designation"], "length_mm": 600, "rail_height_mm": r["H"] / 2,
             "carriage_length_mm": r["L"] + 30, "bottom_clearance_mm": 4}
        for family in ("linear_rail", "linear_carriage"):
            shape = generate(family, v)
            assert shape.is_valid and len(shape.solids()) == 1, (family, r["designation"])
