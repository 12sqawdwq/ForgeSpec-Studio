"""Tie-rod hydraulic cylinders: table-only dimensions, conflicts without substitution, seated O-rings."""

import pytest

from forgespec_geo import library
from forgespec_geo import hydraulics as H
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate
from test_lead_screws import coaxial, design, gaps, part

BASE = {"bore_mm": 80, "rod_mm": 45, "stroke_mm": 200, "mounting": "CA", "tube_wall_mm": 7.5,
        "head_cap_mm": 75, "cap_end_mm": 40, "o_ring_section_mm": "3.55", "extension_mm": 100}


def cylinder(pid="c", **extra):
    return part(pid, "hydraulic_cylinder", **{**BASE, **extra})


def o_ring(pid, designation):
    return {"id": pid, "name": pid, "kind": "standard", "standard": {"standard": "GB/T 3452.1", "designation": designation}, "params": []}


def looked(result):
    return {p["name"]: p["value"] for p in result["design"]["parts"][0]["params"]}


def test_table_values_and_glands_are_looked_up():
    result = analyze(design([cylinder()]))
    assert result["ready"], result
    v = looked(result)
    assert (v["rod_type"], v["rod_thread"], v["tie_rod_thread"], v["port_thread"]) == ("B", "M39x1.5", "M16x1.5", "M22x1.5")
    assert (v["retracted_length_mm"], v["pin_to_shoulder_mm"], v["pin_bore_mm"]) == (419, 491, 31.5)
    assert v["piston_width_mm"] == 184 - 75 - 40
    assert v["piston_groove_diameter_mm"] == pytest.approx(80 - 2 * 2.85)


@pytest.mark.parametrize("extra,field", [
    ({"rod_mm": 36}, "rod_mm"),            # GB/T 2348 rod, but not a B/C rod of bore 80
    ({"bore_mm": 63, "rod_mm": 35}, "bore_mm"),  # row printed with an inconsistent tie-rod thread: unverified
    ({"bore_mm": 70}, "bore_mm"),
    ({"stroke_mm": 210}, "stroke_mm"),
    ({"cap_end_mm": 20}, "cap_end_mm"),
    ({"tube_wall_mm": 20}, "tube_wall_mm"),
])
def test_values_outside_the_tables_raise_conflicts(extra, field):
    result = analyze(design([cylinder(**extra)]))
    assert not result["ready"] and gaps(result, field)


def test_seated_o_rings_and_self_checks():
    v = looked(analyze(design([cylinder()])))
    parts = [cylinder(), o_ring("op", v["piston_o_ring"]), o_ring("or", v["rod_o_ring"])]
    built = build(design(parts, [coaxial("mp", "c", "piston_groove", "op", "axis"), coaxial("mr", "c", "rod_groove", "or", "axis")]))
    assert built["ok"], built
    checks = {c["id"]: c["status"] for c in check(built["jobId"])}
    for cid in ("mp:seal", "mr:seal", "c:seal_groove_from_standard", "c:stroke_reachable", "c:ports_open",
                "c:tie_rods_clear", "c:no_interference", "assembly:interference", "c:bbox"):
        assert checks[cid] == "pass", cid


def test_extension_beyond_stroke_conflicts():
    assert gaps(analyze(design([cylinder(extension_mm=201)])), "extension_mm")


def test_every_verified_bore_builds():
    for r in library.rows(H.SERIES):
        if r.get("status") == "unverified":
            continue
        p = library.get(H.PORTS, r["EE_02"])
        v = {**BASE, "bore_mm": r["bore"], "rod_mm": r["MM_B"], "tube_wall_mm": 5,
             "head_cap_mm": r["FP"] + p["d2_narrow"] / 2 + 5, "cap_end_mm": r["PL"] + p["d2_narrow"] / 2 + 2}
        assert not H.conflicts(v), r["bore"]
        shape = generate("hydraulic_cylinder", v)
        assert shape.is_valid and len(shape.solids()) == 9, r["bore"]
        assert all(ok for _, ok, _ in H.part_checks(v)), r["bore"]
