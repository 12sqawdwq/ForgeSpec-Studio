import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import part_frames
from test_lead_screws import design, gaps, part


def test_b3_frame_mate_coordinates_and_shape():
    v = dict(designation="Y2-132M-4", foot_thickness_mm=12)
    frames = part_frames("y2_motor_frame", v)
    assert {f.origin for f in frames["foot_holes"][1]} == {
        (x, y, 12) for x in (-89, -267) for y in (-108, 108)
    }
    shaft = frames["shaft_end"][1][0]
    assert shaft.origin == (80, 0, 132) and shaft.z == (1, 0, 0)
    result = build(design([part("m", "y2_motor_frame", **v)]))
    assert result["ok"], result
    checks = {c["id"]: c["status"] for c in check(result["jobId"])}
    assert all(
        checks["m:" + k] == "pass"
        for k in ("brep", "bbox", "mount_holes_from_standard", "shaft_end_interface")
    )
    assert gaps(
        analyze(design([part("m", "y2_motor_frame", **v, axial_pitch_mm=140)])),
        "axial_pitch_mm",
    )


@pytest.mark.parametrize(
    "mass,status,share", [(500, "fail", "1225.83"), (300, "warn", "735.50")]
)
def test_four_isolators_screen_equal_load_but_never_certify_a_product(
    mass, status, share
):
    d = design(
        [part("i", "rubber_isolator", designation="JG", equal_share_mass_kg=mass)]
    )
    d["assembly"]["instances"][0]["qty"] = 4
    result = build(d)
    assert result["ok"], result
    checks = {c["id"]: c for c in check(result["jobId"])}
    assert checks["i:plain_sleeve_bore"]["status"] == "pass"
    assert (
        checks["i:load_per_mount"]["status"] == status
        and share in checks["i:load_per_mount"]["message"]
    )
