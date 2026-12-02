"""Handbook ball screws: exact sizes, user length, bearing ends and nut travel."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import JOBS, build, check
from test_lead_screws import coaxial, design, gaps, part


@pytest.mark.parametrize("family,values,field", [
    ("ball_screw", {"designation": "1607", "thread_length_mm": 100}, "designation"),
    ("ball_screw", {"designation": "1605", "thread_length_mm": 10}, "thread_length_mm"),
    ("ball_screw", {"designation": "1605", "thread_length_mm": 100, "nominal_diameter_mm": 20}, "nominal_diameter_mm"),
    ("ball_screw", {"designation": "1605", "thread_length_mm": 100, "stroke_mm": -1}, "stroke_mm"),
    ("ball_nut", {"designation": "16x4.5", "length_mm": 30}, "designation"),
    ("ball_nut", {"designation": "1605", "length_mm": 11}, "length_mm"),
    ("ball_nut", {"designation": "1605", "length_mm": 30, "flange_diameter_mm": 55}, "flange_diameter_mm"),
])
def test_conflicts_preserve_requested_dimensions(family, values, field):
    result = analyze(design([part("s", family, **values)]))
    assert not result["ready"] and gaps(result, field)
    assert next(p["value"] for p in result["design"]["parts"][0]["params"] if p["name"] == field) == values[field]


@pytest.mark.parametrize("offset,stroke,interface,failing", [
    (20, 70, "groove_start", set()),
    (71, 70, "groove_start", {"nut_on_thread"}),
    (20, 71, "groove_start", {"stroke_reachable"}),
    (-50, 70, "fixed_end", set()),
    (-20, 70, "fixed_end", {"nut_on_thread"}),
])
def test_nut_travel_uses_actual_placement(offset, stroke, interface, failing):
    spec = design([part("s", "ball_screw", designation="1605", thread_length_mm=100, stroke_mm=stroke),
                   part("n", "ball_nut", designation="1605", length_mm=30)],
                  [coaxial("m", "s", interface, "n", "axis", offset=offset)])
    out = build(spec)
    assert out["ok"], out
    results = {c["id"].split(":")[-1]: c for c in check(out["jobId"]) if c["id"].startswith("m:")}
    assert {k for k, c in results.items() if c["status"] == "fail"} == failing
    assert {"nut_match", "nut_on_thread", "stroke_reachable"} <= results.keys()
    for shape in JOBS[out["jobId"]].shapes.values():
        assert shape.is_valid and len(shape.solids()) == 1


def test_fixed_and_support_bearings_build_on_their_journals():
    spec = design([part("s", "ball_screw", designation="1605", thread_length_mm=100),
                   part("f", "bearing_pair", bearing="7001C", arrangement="face_to_face"),
                   {"id": "b", "name": "b", "kind": "standard", "standard": {"standard": "GB/T 276", "designation": "6301"}, "params": []}],
                  [coaxial("fixed", "s", "fixed_end", "f", "axis"), coaxial("support", "s", "support_end", "b", "axis")])
    out = build(spec)
    assert out["ok"], out
    results = {c["id"]: c for c in check(out["jobId"])}
    for name in ("fixed:fixed_end", "support:support_end", "f:brep", "s:bbox", "assembly:interference"):
        assert results[name]["status"] == "pass", results[name]
    assert len(JOBS[out["jobId"]].shapes["f"].solids()) == 2


@pytest.mark.parametrize("designation", ["16x2", "32x4", "50x5"])
def test_small_lead_grooves_remove_material_without_splitting_the_shaft(designation):
    from math import pi
    from forgespec_geo.families import generate

    shape = generate("ball_screw", {"designation": designation, "thread_length_mm": 40})
    # Independent shaft-blank volumes from tables 13-1-26/30; cut must remove a real groove.
    d, drive_d, drive_l, thread_d, thread_l, journal_d, journal_l, end_l = {
        "16x2": (16, 10, 24, 12, 14, 12, 44, 15.1),
        "32x4": (32, 18, 41, 20, 24, 20, 58, 18.9),
        "50x5": (50, 30, 81, 35, 32, 35, 73, 26.2),
    }[designation]
    blank = pi / 4 * (drive_d**2 * drive_l + thread_d**2 * thread_l + journal_d**2 * (journal_l + end_l) + d**2 * 40)
    assert shape.is_valid and len(shape.solids()) == 1
    assert 0.65 * blank < shape.volume < 0.995 * blank
