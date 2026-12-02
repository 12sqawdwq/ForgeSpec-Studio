import pytest

from forgespec_geo import hoisting as h, library


@pytest.mark.parametrize(
    "family,generate,params",
    [
        ("crane_hook", h.hook, dict(stock_mm=36, bend_radius_mm=48)),
        ("pulley_block", h.pulley, dict(rope_mm=12, side_gap_mm=3, plate_mm=6, bore_mm=20, crossbeam_mm=30)),
        ("rope_drum", h.drum, dict(rope_mm=14, length_mm=64, flange_thickness_mm=8)),
        ("trough_idler", h.idler, dict(base_face_offset_mm=8)),
    ],
)
def test_reviewed_rows_build_at_their_datum_dimensions(family, generate, params):
    for r in library.rows(h.TABLES[family]):
        v = dict(params)
        v[h.KEYS[family]] = r["D"] if h.KEYS[family] == "diameter_mm" else r["designation"]
        if family == "rope_drum":
            v["flange_diameter_mm"] = r["D"] + 60
        shape = generate(v)
        assert shape.is_valid and all(passed for _, passed, _ in h.part_checks(family, v, shape)), r


@pytest.mark.parametrize(
    "family,v,field",
    [
        ("crane_hook", dict(designation="1.6 M M4", capacity_t=2), "capacity_t"),
        ("rope_drum", dict(diameter_mm=400, rope_mm=13), "rope_mm"),
        ("pulley_block", dict(diameter_mm=450, rope_mm=12), "diameter_mm"),
        ("trough_idler", dict(designation="G404", belt_width_mm=1000), "belt_width_mm"),
    ],
)
def test_outside_checked_selection_offers_choices(family, v, field):
    key, _, options = h.conflicts(family, v)[0]
    assert key == field and options
