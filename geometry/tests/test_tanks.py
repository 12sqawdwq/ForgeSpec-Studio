"""Hydraulic tanks: handbook rules for suction, return, floor clearance and volume, with the
accessories taken from the handbook tables."""

import pytest

from forgespec_geo import tanks as T
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate
from test_lead_screws import design, gaps, part

BASE = {"capacity_l": 100, "length_mm": 650, "width_mm": 450, "height_mm": 500, "wall_mm": 5, "baffle_height_mm": 260,
        "suction_filter": "TF-40", "breather": "EF1-25", "return_pipe_od_mm": 25, "level_gauge_length_mm": 160}


def tank(**extra):
    return part("t", "hydraulic_tank", **{**BASE, **extra})


def test_demonstration_tank_passes_every_check():
    built = build(design([tank()]))
    assert built["ok"], built
    checks = {c["id"]: c for c in check(built["jobId"]) if c["id"].startswith("t:")}
    for name in ("volume_target", "suction_clearance", "return_clearance", "baffle_separates", "breather_above_oil",
                 "level_visible", "floor_clearance", "no_interference", "brep", "bbox"):
        assert checks[f"t:{name}"]["status"] == "pass", (name, checks[f"t:{name}"]["message"])


def test_oil_volume_is_the_inner_box_less_submerged_parts():
    lay = T.layout(BASE)
    # inner 640 x 440, oil 0.8 x 490 = 392 mm; baffle 5 x 440 x 260; TF-40 D62 over L1 110 less the 5 mm wall;
    # EF1-25 basket stays above the oil; return pipe annulus OD 25 / ID 20 from 75 to 392 mm
    expect = 640 * 440 * 392 - 5 * 440 * 260 - 3.14159265 * 31 ** 2 * 105 - 3.14159265 / 4 * (25 ** 2 - 20 ** 2) * (392 - 75)
    assert T.oil_volume_l(lay) == pytest.approx(expect / 1e6, rel=1e-6)


@pytest.mark.parametrize("extra,field", [({"capacity_l": 120}, "capacity_l"), ({"suction_filter": "TF-50"}, "suction_filter"),
                                         ({"breather": "EF9-150"}, "breather"), ({"return_pipe_od_mm": 30}, "return_pipe_od_mm"),
                                         ({"leg_height_mm": 140}, "leg_height_mm"), ({"height_mm": 420}, "height_mm"),
                                         ({"level_gauge_length_mm": 250}, "level_gauge_length_mm")])
def test_values_outside_the_tables_and_rules_conflict(extra, field):
    result = analyze(design([tank(**extra)]))
    assert not result["ready"] and gaps(result, field)


def test_short_tank_fails_the_suction_rule():
    # TF-160: L1 200 from the outer end face at -325 puts the tip at -125, 122.5 mm from the baffle face; 3D = 144 (M48)
    checks = dict((n, ok) for n, ok, _ in T.part_checks({**BASE, "suction_filter": "TF-160"}))
    assert checks["suction_clearance"] is False


@pytest.mark.parametrize("f", ["TF-25", "TF-40", "TF-63", "TF-100", "TF-160"])
def test_every_filter_builds(f):
    shape = generate("hydraulic_tank", {**BASE, "length_mm": 900, "suction_filter": f, "breather": "EF3-40"})
    assert shape.is_valid and len(shape.solids()) == 6
