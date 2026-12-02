"""Pipe flange joints and compression fittings: table-only dimensions, conflicts without
substitution, bolted flanges and fitting self-checks."""

import pytest

from forgespec_geo import library
from forgespec_geo import piping as P
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate
from test_lead_screws import design, gaps, part

JOINT = {"dn": 50, "pn": "16"}


def looked(result, pid):
    return {p["name"]: p["value"] for p in next(x for x in result["design"]["parts"] if x["id"] == pid)["params"]}


def bolted(bolt="ISO 4017"):
    d = design([part("f", "pipe_flange_joint", **JOINT)])
    d["parts"] += [{"id": "bolt", "name": "bolt", "kind": "standard", "standard": {"standard": bolt, "designation": "M16"}, "params": []},
                   {"id": "nut", "name": "nut", "kind": "standard", "standard": {"standard": "ISO 4032", "designation": "M16"}, "params": []}]
    d["assembly"]["instances"] += [{"id": "bolts", "partId": "bolt", "qty": 4}, {"id": "nuts", "partId": "nut", "qty": 4}]
    d["assembly"]["mates"] += [{"id": "mb", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "f", "interface": "bolt_holes"}, "type": "fastened"},
                               {"id": "mn", "a": {"instanceId": "bolts", "interface": "thread"}, "b": {"instanceId": "nuts", "interface": "thread"}, "type": "fastened"}]
    return d


def test_dn50_pn16_takes_every_dimension_from_the_tables():
    v = looked(analyze(design([part("f", "pipe_flange_joint", **JOINT)])), "f")
    assert [v[k] for k in ("flange_od_mm", "bolt_circle_mm", "bolt_hole_mm", "bolt_count", "bolt_size", "flange_thickness_mm", "raised_face_mm", "pipe_od_mm")] == \
        [165, 125, 18, 4, "M16", 18, 102, 60.3]


@pytest.mark.parametrize("extra,field", [
    ({"flange_type": "PL"}, "flange_type"),  # GB/T 9119 has no dimension table in the handbook
    ({"pn": "25"}, "pn"),
    ({"pn": "PN16"}, "pn"),
    ({"pipe_series": "III"}, "pipe_series"),
    ({"dn": 55}, "dn"),
    ({"bolt_size": "M12"}, "bolt_size"),
    ({"bolt_count": 8}, "bolt_count"),
    ({"pipe_length_mm": 100}, "pipe_wall_mm"),
])
def test_flange_values_outside_the_tables_raise_conflicts(extra, field):
    result = analyze(design([part("f", "pipe_flange_joint", **{**JOINT, **extra})]))
    assert not result["ready"] and gaps(result, field)


def test_bolted_joint_checks_count_length_and_alignment():
    r = analyze(bolted())
    assert r["errors"] == [] and r["gaps"] == [], r
    bolt = looked(r, "bolt")
    assert bolt["clamp_length_mm"] == 39  # figure 10-2-20: C includes f1; two 18 mm flanges and a 3 mm gasket
    out = build(bolted())
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert out["ok"] and [c for c in checks.values() if c["status"] == "fail"] == [], [c for c in checks.values() if c["status"] == "fail"]
    for cid in ("f:dims_from_standard", "f:bolt_holes_aligned", "f:gasket_seated", "mb:fit", "mb:length", "bolts:through_bolt", "f:no_interference"):
        assert checks[cid]["status"] == "pass", cid
    assert next(i["qty"] for i in r["design"]["assembly"]["instances"] if i["id"] == "bolts") == 4


def test_every_flange_row_builds():
    for r in library.rows(P.FLANGE):
        v = {"dn": r["DN"], "pn": str(r["PN"]), "pipe_length_mm": 50, "pipe_wall_mm": 3}
        assert not P.flange_conflicts(v), r["designation"]
        shape = generate("pipe_flange_joint", v)
        assert shape.is_valid and len(shape.solids()) == 5, r["designation"]
        assert all(ok for _, ok, _ in P.flange_checks(v)), r["designation"]


@pytest.mark.parametrize("shape,solids", [("straight", 3), ("elbow", 3)])
def test_od12_fittings_build_from_the_tables(shape, solids):
    result = analyze(design([part("k", "compression_fitting", tube_od_mm=12, series="L", shape=shape)]))
    assert result["ready"], result
    v = looked(result, "k")
    assert (v["body_thread"], v["bore_mm"], v["nut_across_flats_mm"]) == ("M18x1.5", 10, 22)
    built = build(design([part("k", "compression_fitting", tube_od_mm=12, series="L", shape=shape)]))
    checks = {c["id"]: c["status"] for c in check(built["jobId"])}
    for cid in ("k:dims_from_standard", "k:tube_seated", "k:nut_on_thread", "k:no_interference", "k:bbox"):
        assert checks[cid] == "pass", cid


def test_fitting_conflicts_and_every_row_builds():
    assert gaps(analyze(design([part("k", "compression_fitting", tube_od_mm=12, series="LL")])), "tube_od_mm")
    assert gaps(analyze(design([part("k", "compression_fitting", tube_od_mm=13, series="L")])), "tube_od_mm")
    for r in library.rows(P.FITTING):
        for shape in ("straight", "elbow"):
            v = {"tube_od_mm": r["D0"], "series": r["series"], "shape": shape, "tube_length_mm": 30, "tube_wall_mm": 1}
            s = generate("compression_fitting", v)
            assert s.is_valid and len(s.solids()) == 5, (r["designation"], shape)
            assert all(ok for _, ok, _ in P.fitting_checks(v)), (r["designation"], shape)
