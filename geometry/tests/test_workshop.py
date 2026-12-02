import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate, part_frames
from test_lead_screws import design, gaps, part


TABLE = dict(length_mm=400, width_mm=250, height_mm=60, slot_count=3, slot_width_mm=14, pitch_mm=80)
KNOB = dict(diameter_mm=30, height_mm=20, module_mm=0.3, thread="M6")
SHAFT = dict(
    left_diameter_mm=30,
    middle_diameter_mm=40,
    right_diameter_mm=35,
    left_length_mm=60,
    middle_length_mm=100,
    right_length_mm=80,
    chamfer_mm=1,
    center_diameter_mm=2.5,
)
WHEEL = dict(diameter_mm=160, bore_diameter_mm=16)


@pytest.mark.parametrize("width,under,height,depth", [(12, 19, 8, 20), (14, 23, 9, 23), (18, 30, 12, 30)])
def test_through_slot_lips_at_both_table_ends(width, under, height, depth):
    v = dict(TABLE, slot_width_mm=width)
    body = generate("t_slot_table", v)
    assert body.is_valid and len(body.solids()) == 1
    assert [f.origin for f in part_frames("t_slot_table", v)["slots"][1]] == [
        (0, y, 60 - depth + height) for y in (-80, 0, 80)
    ]
    for x in (-199, 199):
        for y in (-80, 0, 80):
            for z, opening in [(60 - depth + 0.5, under), (60 - depth + height + 0.5, width)]:
                assert not body.is_inside((x, y + opening / 2 - 0.1, z)) and body.is_inside(
                    (x, y + opening / 2 + 0.1, z)
                )
            assert body.is_inside((x, y, 60 - depth - 0.1))


@pytest.mark.parametrize("d,mouth", [(2, 6.3), (2.5, 8), (3.15, 10)])
def test_both_shaft_ends_have_protected_centres(d, mouth):
    body = generate("shaft_ends", dict(SHAFT, center_diameter_mm=d))
    assert body.is_valid and len(body.solids()) == 1
    for z in (0.01, 239.99):
        assert not body.is_inside((mouth / 2 - 0.1, 0, z)) and body.is_inside((mouth / 2 + 0.1, 0, z))


@pytest.mark.parametrize("m,pitch", [(0.2, 0.628), (0.3, 0.942), (0.4, 1.257), (0.5, 1.571)])
def test_knurl_annotation_and_tap_drill(m, pitch):
    v = dict(KNOB, module_mm=m)
    result = analyze(design([part("k", "knurled_knob", **v)]))
    assert result["ready"]
    assert (
        next(p for p in result["design"]["parts"][0]["params"] if p["name"] == "knurl_pitch_mm")["value"] == pitch
    )
    body = generate("knurled_knob", v)
    assert (
        body.is_valid
        and len(body.solids()) == 1
        and not body.is_inside((2.49, 0, 10))
        and body.is_inside((2.51, 0, 10))
    )


@pytest.mark.parametrize(
    "kind,v,field,requested,option",
    [
        ("handwheel", WHEEL, "bore_diameter_mm", 18, "16"),
        ("handwheel", WHEEL, "keyway_width_mm", 6, "5"),
        ("t_slot_table", TABLE, "pitch_mm", 75, "80"),
        ("shaft_ends", SHAFT, "center_diameter_mm", 2.7, "2.5"),
        ("knurled_knob", KNOB, "module_mm", 0.35, "0.3"),
    ],
)
def test_conflicts_keep_user_value_and_offer_standard(kind, v, field, requested, option):
    result = analyze(design([part("p", kind, **{**v, field: requested})]))
    assert gaps(result, field) and option in {o["value"] for q in result["questions"] for o in q["options"]}
    assert next(p for p in result["design"]["parts"][0]["params"] if p["name"] == field)["value"] == requested


def test_wheel_and_grip_fit_the_keyed_hub_and_journal():
    built = build(design([part("w", "handwheel", **WHEEL)]))
    assert built["ok"], built
    results = {c["id"]: c["status"] for c in check(built["jobId"])}
    assert results["w:keyway_from_standard"] == results["w:dims_from_standard"] == results["w:brep"] == "pass"
    wheel, grip = generate("handwheel", WHEEL).solids()
    assert wheel.is_valid and grip.is_valid and (wheel & grip) is None
