import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from test_lead_screws import design, gaps, part


@pytest.mark.parametrize(
    "family,values,expected",
    [
        ("jaw_clutch", dict(bore_mm=40, teeth=5, hub_length_mm=26), ["teeth_mesh", "guide_key"]),
        (
            "shoe_brake",
            dict(diameter_mm=200, stock_mm=14, shoe_angle_deg=70, spring_turns=12, thruster_x_mm=240),
            ["shoe_contacts_wheel"],
        ),
        *[("disc_brake", dict(designation=model), ["mounting_pattern"]) for model in ("QPZ5-3", "QPBZ12-3", "QPWZ8-2")],
    ],
)
def test_reviewed_pose(family, values, expected):
    result = build(design([part("p", family, **values)]))
    assert result["ok"], result
    checks = {c["id"]: c["status"] for c in check(result["jobId"])}
    for name in [*expected, "brep", "bbox", "no_interference"]:
        assert checks["p:" + name] == "pass", checks


def test_disc_example_bore_cannot_override_marking():
    result = analyze(design([part("p", "disc_brake", designation="QPWZ8-2", bore_mm=80)]))
    assert gaps(result, "bore_mm") and result["questions"][0]["options"][0]["value"] == "90"
