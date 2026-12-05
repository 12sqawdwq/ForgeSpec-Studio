"""Bearing housings take every dimension from GB/T 7810 (housed units) and GB/T 7813 (SN plummer
blocks): the unit or housing follows from the shaft, a shaft the table does not list is a conflict,
and a bearing seated in an SN housing must be one the table lists for it."""

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.housings import unit_gen
from pytest import approx

from test_assemblies import custom, design, gaps, std


def looked_up(r, pid="h"):
    return {p["name"]: p["value"] for p in next(x for x in r["design"]["parts"] if x["id"] == pid)["params"]}


def test_ucp208_matches_the_published_table_and_takes_m12_bolts():
    p = looked_up(analyze(design([custom("h", "bearing_unit", bore_diameter_mm=40)], [("h", "h", 1)], [])))
    # table 8-2-109: UCP 208, H 49.2, J 136, N 13 -> M12 is the largest first-choice thread through 13 mm
    assert [p[k] for k in ("size", "bearing", "centre_height_mm", "bolt_spacing_mm", "bolt_hole_mm", "bolt_size")] == ["UCP 208", "UC 208", 49.2, 136, 13, "M12"]
    box = unit_gen(p).bounding_box()
    assert (box.min.Z, box.max.Z) == approx((0, 98.8), abs=1e-6)


def test_flange_units_and_the_3_series():
    p = looked_up(analyze(design([custom("h", "bearing_unit", bore_diameter_mm=25, unit_type="UCFLU", insert="UEL")], [("h", "h", 1)], [])))
    assert p["size"] == "UELFLU 205" and p["centre_offset_mm"] == 19
    assert looked_up(analyze(design([custom("h", "bearing_unit", bore_diameter_mm=50, series="3")], [("h", "h", 1)], [])))["size"] == "UCP 310"


def test_a_bore_outside_the_table_is_a_conflict():
    r = analyze(design([custom("h", "bearing_unit", bore_diameter_mm=27)], [("h", "h", 1)], []))
    assert "h:bore_diameter_mm:conflict" in gaps(r)
    assert {o["value"] for o in r["questions"][0]["options"]} == {"25", "30", "20"}


def plummer(bearing):
    return design([custom("h", "plummer_block", shaft_diameter_mm=30), std("b", "GB/T 281", bearing), custom("s", "shaft", diameter_mm=30, length_mm=200),
                   std("bolt", "ISO 4017", "M12"), std("nut", "ISO 4032", "M12")],
                  [("h", "h", 1), ("b", "b", 1), ("s", "s", 1), ("bolts", "bolt", 2), ("nuts", "nut", 2)],
                  [("b", "axis", "h", "seat", "coaxial", {}), ("s", "axis", "h", "axis", "coaxial", {}),
                   ("bolts", "thread", "h", "bolt_holes", "fastened", {}), ("bolts", "thread", "nuts", "thread", "fastened", {})])


def test_sn507_seats_a_listed_bearing_and_bolts_down():
    r = analyze(plummer("1207K"))
    p = looked_up(r)
    assert [p[k] for k in ("size", "bearing_outer_diameter_mm", "seat_width_mm", "centre_height_mm", "bolt_size")] == ["SN 507", 72, 33, 50, "M12"]
    assert r["errors"] == [] and gaps(r) == []
    out = build(plummer("1207K"))
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert out["ok"] and [c for c in checks.values() if c["status"] == "fail"] == []
    assert checks["m0:seat"]["status"] == "pass" and "Ø15" in checks["m2:fit"]["message"]  # printed hole N1, not ISO 273


def test_a_bearing_the_housing_does_not_list_fails_the_seat_check():
    out = build(plummer("1208K"))
    seat = next(c for c in check(out["jobId"]) if c["id"] == "m0:seat")
    assert seat["status"] == "fail" and "not listed for SN 507" in seat["message"] and "D 80" in seat["message"]
