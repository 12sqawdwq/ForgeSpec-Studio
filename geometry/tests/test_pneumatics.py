"""ISO 15552 pneumatic cylinders and vacuum grippers: table-only dimensions, conflicts without
substitution, flange mounting and gripper self-checks."""

import pytest

from forgespec_geo import library
from forgespec_geo import pneumatics as P
from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate
from test_lead_screws import coaxial, design, gaps, part

CYL = {"bore_mm": 50, "rod_mm": 20, "stroke_mm": 100, "mounting": "MF1"}
GRIP = {"cup_diameter_mm": 40, "cup_count": 4, "plate_length_mm": 300, "plate_width_mm": 200, "plate_thickness_mm": 12,
        "holder_thread": "M10", "holder_diameter_mm": 20, "holder_length_mm": 40, "cup_height_mm": 20, "payload_kg": 2}


def looked(result):
    return {p["name"]: p["value"] for p in result["design"]["parts"][0]["params"]}


def o_ring(pid, designation):
    return {"id": pid, "name": pid, "kind": "standard", "standard": {"standard": "GB/T 3452.1", "designation": designation}, "params": []}


def test_iso_cylinder_takes_rod_port_and_flange_from_the_tables():
    result = analyze(design([part("c", "pneumatic_cylinder", **CYL)]))
    assert result["ready"], result
    v = looked(result)
    assert (v["rod_thread"], v["port_thread"], v["mount_thread"], v["frame_bolt"]) == ("M16x1.5", "G1/4", "M8", "M8")
    assert (v["retracted_length_mm"], v["flange_face_to_shoulder_mm"], v["flange_hole_mm"]) == (243, 25, 9)


@pytest.mark.parametrize("extra,field", [
    ({"rod_mm": 25}, "rod_mm"),          # bore 50 has rod 20 only
    ({"bore_mm": 160}, "bore_mm"),       # in table 23-4-96 but without a rod diameter
    ({"bore_mm": 45}, "bore_mm"),
    ({"stroke_mm": 105}, "stroke_mm"),
    ({"head_cap_mm": 10}, "head_cap_mm"),  # too thin for BG 17 and the G1/4 port
])
def test_cylinder_values_outside_the_tables_raise_conflicts(extra, field):
    result = analyze(design([part("c", "pneumatic_cylinder", **{**CYL, **extra})]))
    assert not result["ready"] and gaps(result, field)


@pytest.mark.parametrize("mounting", ["MF1", "MF2"])
def test_flange_mounted_cylinder_builds_and_checks(mounting):
    values = {**CYL, "mounting": mounting, "o_ring_section_mm": "2.65", "extension_mm": 40}
    v = looked(analyze(design([part("c", "pneumatic_cylinder", **values)])))
    parts = [part("c", "pneumatic_cylinder", **values),
             o_ring("op", v["piston_o_ring"]), o_ring("or", v["rod_o_ring"])]
    built = build(design(parts, [coaxial("mp", "c", "piston_groove", "op", "axis"), coaxial("mr", "c", "rod_groove", "or", "axis")]))
    assert built["ok"], built
    checks = {c["id"]: c for c in check(built["jobId"])}
    for cid in ("c:mount_from_standard", "c:stroke_reachable", "c:ports_open", "c:seal_groove_from_standard", "c:no_interference",
                "mp:seal", "mr:seal", "assembly:interference", "c:bbox"):
        assert checks[cid]["status"] == "pass", (cid, checks[cid]["message"])


def test_every_verified_bore_builds():
    for r in library.rows(P.PROFILE):
        v = {**CYL, "bore_mm": r["bore"], "rod_mm": r["MM"], "o_ring_section_mm": "2.65"}
        assert not P.conflicts(v), r["bore"]
        shape = generate("pneumatic_cylinder", v)
        assert shape.is_valid and len(shape.solids()) == 6, r["bore"]
        assert all(ok for _, ok, _ in P.part_checks(v)), (r["bore"], P.part_checks(v))


def test_vacuum_gripper_counts_holders_and_holding_force():
    result = analyze(design([part("g", "vacuum_gripper", **GRIP)]))
    assert result["ready"], result
    v = looked(result)
    assert (v["breakaway_force_n"], v["effective_diameter_mm"], v["holder_nut"]) == (69.6, 26.5, "GB/T 6170 M10")
    built = build(design([part("g", "vacuum_gripper", **GRIP)]))
    checks = {c["id"]: c["status"] for c in check(built["jobId"])}
    for cid in ("g:fastener_count", "g:cups_clear", "g:holding_force", "g:no_interference", "g:bbox"):
        assert checks[cid] == "pass", cid


def test_gripper_conflicts_and_weak_holding():
    for diameter in (40, 60):
        replay = {**GRIP, "holder_diameter_mm": diameter, "holder_length_mm": 200, "cup_height_mm": 100}
        result = build(design([part("g", "vacuum_gripper", **replay)]))
        assert not result["ok"] and gaps(result, "holder_diameter_mm")
    assert gaps(analyze(design([part("g", "vacuum_gripper", **{**GRIP, "cup_diameter_mm": 35})])), "cup_diameter_mm")
    assert gaps(analyze(design([part("g", "vacuum_gripper", **{**GRIP, "plate_length_mm": 100, "pitch_x_mm": 80})])), "plate_length_mm")
    # Case 3 (vertical cup), 10 kg, mu 0.5, S 2: 10 / 0.5 x 9.81 x 2 / 4 = 98.1 N > 69.6 N
    weak = {**GRIP, "payload_kg": 10, "load_case": "3"}
    assert dict((n, ok) for n, ok, _ in P.gripper_checks(weak))["holding_force"] is False
