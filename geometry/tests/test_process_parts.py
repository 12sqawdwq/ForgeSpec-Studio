import json

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import JOBS, build, check
from test_lead_screws import design, gaps, part

CAST = dict(process="sand_aluminium", length_mm=150, width_mm=100, height_mm=60, radius_mm=3)
BEND = dict(
    length_mm=60,
    width_mm=50,
    height_mm=40,
    wall_mm=2,
    bend_condition="08/10 annealed perpendicular",
    hole_diameter_mm=6,
    hole_center_mm=35,
)
COVER = dict(
    length_mm=120,
    width_mm=80,
    height_mm=25,
    wall_mm=2,
    rib_mm=1,
    rib_height_mm=3,
    pilot_mm=3,
    boss_od_mm=8,
    boss_height_mm=7,
)


@pytest.mark.parametrize(
    "family,v,names",
    [
        ("cast_shell", CAST, ("wall_min", "draft_applied")),
        ("bent_sheet", BEND, ("bend_radius_min", "hole_edge_distance")),
        ("plastic_cover", COVER, ("wall_uniform", "rib_ratio", "boss_wall")),
    ],
)
def test_built_process_geometry(family, v, names):
    b = build(design([part("p", family, **v)]))
    assert b["ok"], b
    checks = {c["id"]: c["status"] for c in check(b["jobId"])}
    assert all(checks["p:" + n] == "pass" for n in (*names, "brep", "bbox"))
    solid = JOBS[b["jobId"]].shapes["p"]
    if family == "cast_shell":
        assert not solid.is_inside((0.3, 50, 5)) and solid.is_inside((0.3, 50, 55))
        assert solid.is_inside((75, 50, 2.9)) and not solid.is_inside((75, 50, 3.1))
    elif family == "plastic_cover":
        assert solid.is_inside((30, 20, 1.9)) and not solid.is_inside((30, 20, 3)) and solid.is_inside((32.5, 20, 3))
        assert solid.is_inside((60, 40, 4.9)) and not solid.is_inside((60, 40, 5.1))
    else:
        assert not solid.is_inside((35, 25, 1)) and solid.is_inside((38.1, 25, 1))


@pytest.mark.parametrize(
    "family,v,extra,key",
    [
        ("cast_shell", CAST, {"process": "die_cast"}, "process"),
        ("cast_shell", CAST, {"wall_mm": 2.9}, "wall_mm"),
        ("bent_sheet", BEND, {"radius_mm": 0.9}, "radius_mm"),
        ("bent_sheet", BEND, {"hole_center_mm": 9.9}, "hole_center_mm"),
        ("plastic_cover", COVER, {"rib_height_mm": 3.1}, "rib_mm"),
        ("plastic_cover", COVER, {"boss_od_mm": 5.4}, "boss_od_mm"),
    ],
)
def test_inapplicable_process_and_below_limit_conflict(family, v, extra, key):
    assert gaps(analyze(design([part("p", family, **(v | extra))])), key)


def test_ht250_blank_exported_bom():
    blank = part("blank", "block", length_mm=160, width_mm=90, height_mm=80) | {"material": "HT250"}
    result = build(design([blank]))
    assert result["ok"], result
    assert result["bboxMm"] == [160, 90, 80]
    assert any(c["id"] == "blank:material_from_standard" and c["status"] == "pass" for c in check(result["jobId"]))
    row = json.loads((JOBS[result["jobId"]].dir / "report.json").read_text())["bom"][0]
    assert row == result["bom"][0] and row["material"] == "HT250"
    assert (
        row["materialProperties"]["class_density_kg_m3"] == 7250
        and row["materialProperties"]["separate_bar_min_tensile_mpa"] == 250
    )
