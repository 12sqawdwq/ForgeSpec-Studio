"""Riveted lap joints: GB/T 12618.1 blind rivets and GB/T 867 solid rivets in a single row, checked against
GB/T 152.1 pitch, edge distances and holes (tables 6-2-2, 6-2-4) and the grip ranges of table 6-2-16."""

from forgespec_geo.analysis import analyze

from test_assemblies import custom, design, gaps
from test_fasteners import checks, params


def lap(rivet=None, qty=5, **kw):
    v = dict(rivet_diameter_mm=4, sheet_thickness_mm=3, rivet_count=5, pitch_mm=25, edge_distance_mm=8)
    v.update(kw)
    r = rivet or dict(diameter_mm=4, grip_mm=6)
    return design([custom("lap", "riveted_lap", **v), custom("rivet", "rivet", **r)],
                  [("lap", "lap", 1), ("rivet", "rivet", qty)], [("rivet", "axis", "lap", "rivet_holes", "coaxial", {})])


def test_blind_rivet_lap_of_two_aluminium_sheets():
    d = lap()
    r = analyze(d)
    # table 6-2-16 d 4: hole 4.2/4.1, grip 5.0~6.5 -> l 10; note 3: e2 >= 1.8d = 7.2; max pitch min(8d0, 12δ) = 33.6
    assert (params(r, "rivet")["length_mm"], params(r, "lap")["hole_diameter_mm"], params(r, "lap")["side_edge_mm_range"]) == (10, 4.2, "7.20~16.80")
    c = checks(d)
    assert c["m0:edge_distance"]["status"] == "pass", c["m0:edge_distance"]["message"]
    assert c["m0:grip_range"]["status"] == "pass" and "5..6.5" in c["m0:grip_range"]["message"]
    assert c["assembly:interference"]["status"] == "pass", c["assembly:interference"]["message"]


def test_layout_and_rivet_off_the_tables_conflict_or_fail():
    assert "lap:pitch_mm:conflict" in gaps(analyze(lap(pitch_mm=40)))  # > 8d0 = 33.6
    assert "lap:edge_distance_mm:conflict" in gaps(analyze(lap(edge_distance_mm=6)))  # e2 = e1 < 1.8d = 7.2
    assert "lap:rivet_diameter_mm:conflict" in gaps(analyze(lap(rivet_diameter_mm=3.5)))
    assert "rivet:length_mm:conflict" in gaps(analyze(lap(rivet=dict(diameter_mm=4, grip_mm=6, length_mm=8))))  # l 8: 3.0~5.0
    c = checks(lap(rivet=dict(diameter_mm=4, grip_mm=4)))  # stated grip 4 against two 3 mm sheets
    assert c["m0:grip_range"]["status"] == "fail" and "joint thickness 6" in c["m0:grip_range"]["message"]


def test_solid_rivet_length_from_table_6_2_3():
    d = lap(rivet=dict(rivet_type="solid", diameter_mm=4, grip_mm=6), rivet_type="solid", sheet_material="steel", edge_distance_mm=9)
    r = analyze(d)
    # GB/T 152.1 d 4 -> d0 4.1; aluminium rivet l >= 6 + 1.4 x 4 = 11.6 -> GB/T 867 l 12 (7~50)
    assert (params(r, "rivet")["length_mm"], params(r, "lap")["hole_diameter_mm"]) == (12, 4.1)
    c = checks(d)
    assert c["m0:edge_distance"]["status"] == "pass", c["m0:edge_distance"]["message"]  # steel: e1 >= 2d0 = 8.2
    assert c["m0:grip_range"]["status"] == "pass", c["m0:grip_range"]["message"]
