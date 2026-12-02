import math

import pytest

from forgespec_geo import library
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate
from forgespec_geo.planar import cam_state
from test_lead_screws import design, gaps, part


cam = dict(
    base_radius_mm=40,
    roller_radius_mm=6,
    lift_mm=20,
    rise_deg=120,
    return_deg=90,
    pressure_limit_deg=30,
    thickness_mm=8,
)
link = dict(
    ground_mm=200, crank_mm=60, coupler_mm=180, rocker_mm=150, pin_diameter_mm=10, link_width_mm=18, thickness_mm=6
)


def test_roller_centre_follows_parabolic_strokes_and_high_dwell():
    for angle, lift in [(30, 2.5), (60, 10), (90, 17.5), (205, 20), (292.5, 17.5), (337.5, 2.5)]:
        assert cam_state(cam, math.radians(angle))[0] == pytest.approx(46 + lift)
    body, roller = generate("cam_follower", cam).children
    assert body.is_valid and body.distance_to(roller) < 1e-6
    assert body.is_inside((39.9, 0, 4)) and not body.is_inside((40.1, 0, 4))


@pytest.mark.parametrize("slots", [r["slots"] for r in library.rows("Geneva ratios")])
def test_checked_geneva_wheel_has_open_radial_slots(slots):
    wheel, driver = generate(
        "geneva", dict(slots=slots, center_distance_mm=80, pin_radius_mm=2, thickness_mm=4)
    ).children
    assert wheel.is_valid and driver.is_valid and len(wheel.solids()) == 1
    radius = 80 * math.cos(math.pi / slots) - 0.1
    for i in range(2 * slots):
        angle = i * math.pi / slots
        assert wheel.is_inside((radius * math.cos(angle), radius * math.sin(angle), 0)) == bool(i % 2)


def test_untabulated_slot_count_offers_standard_choices():
    result = analyze(design([part("m", "geneva", slots=11, center_distance_mm=80, pin_radius_mm=2, thickness_mm=4)]))
    assert gaps(result, "slots") and {o["value"] for o in result["questions"][0]["options"]} >= {"4", "12"}


@pytest.mark.parametrize(
    "family,values,motion,expected",
    [
        ("four_bar", link, "grashof_crank", "pass"),
        ("four_bar", dict(link, ground_mm=100, crank_mm=90, coupler_mm=40, rocker_mm=115), "grashof_crank", "fail"),
        ("cam_follower", cam, "pressure_angle_limit", "pass"),
        ("cam_follower", dict(cam, pressure_limit_deg=10), "pressure_angle_limit", "fail"),
        ("geneva", dict(slots=4, center_distance_mm=80, pin_radius_mm=4, thickness_mm=6), "no_interference", "pass"),
    ],
)
def test_mechanism_self_checks(family, values, motion, expected):
    built = build(design([part("m", family, **values)]))
    assert built["ok"], built
    results = {c["id"]: c["status"] for c in check(built["jobId"])}
    assert results["m:" + motion] == expected
    assert results["m:no_interference"] == results["m:brep"] == results["m:bbox"] == "pass"
    if family == "geneva":
        assert results["m:slot_count"] == "pass"
    if family == "four_bar":
        assert results["m:pins_match_holes"] == "pass"
