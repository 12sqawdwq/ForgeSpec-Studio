"""GB/T 5796 trapezoidal screw and nut: table-only thread dimensions, conflicts and mate checks."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import JOBS, build, check


def part(pid, family, **values):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in values.items()]}


def design(parts, mates=()):
    return {"name": "Lead screw", "parts": parts, "assembly": {"id": "a", "name": "a",
            "instances": [{"id": p["id"], "partId": p["id"], "qty": 1} for p in parts], "mates": list(mates)}}


def coaxial(mid, a, ai, b, bi, **extra):
    return {"id": mid, "type": "coaxial", "a": {"instanceId": a, "interface": ai}, "b": {"instanceId": b, "interface": bi}, **extra}


def gaps(result, field):
    return [g for g in result["gaps"] if g["param"] == field and g["required"]]


def test_thread_dimensions_come_from_the_table():
    result = analyze(design([part("s", "trapezoidal_screw", thread="Tr 24 × 5", length_mm=200)]))
    assert result["ready"], result
    looked = {p["name"]: p for p in result["design"]["parts"][0]["params"] if p["source"] == "standard"}
    assert looked["minor_diameter_mm"]["value"] == 18.5
    assert looked["pitch_diameter_mm"]["value"] == 21.5
    assert looked["crest_clearance_mm"]["value"] == 0.25


@pytest.mark.parametrize("params,field", [
    ({"thread": "Tr24x6"}, "thread"),          # not a GB/T 5796.3 combination
    ({"thread": "Tr36x6"}, "thread"),          # printed D4 contradicts the profile: unverified, not used
    ({"nominal_diameter_mm": 25}, "nominal_diameter_mm"),
    ({"journal_diameter_mm": 20, "journal_length_mm": 30}, "journal_diameter_mm"),  # not below d3 18.5
])
def test_non_standard_requests_raise_conflicts_without_substitution(params, field):
    values = {"thread": "Tr24x5", "length_mm": 200, **params}
    result = analyze(design([part("s", "trapezoidal_screw", **values)]))
    assert not result["ready"] and gaps(result, field)
    assert next(p["value"] for p in result["design"]["parts"][0]["params"] if p["name"] == field) == params[field]


def screw_and_nut(offset, angle=0, stroke=250):
    return design([part("s", "trapezoidal_screw", thread="Tr20x4", length_mm=200, journal_diameter_mm=15, journal_length_mm=20, stroke_mm=stroke),
                   part("n", "trapezoidal_nut", thread="Tr20x4", length_mm=36, outer_diameter_mm=36)],
                  [coaxial("m", "s", "axis", "n", "axis", offset=offset, angle=angle)])


@pytest.mark.parametrize("offset,angle,stroke,failing", [
    (60, 0, 100, set()),                       # 40 mm = 10 pitches from the thread start
    (62, 180, 100, set()),                     # half a pitch further needs half a turn
    (62, 0, 100, {"thread_phase"}),
    (60, 0, 125, {"stroke_reachable"}),        # threaded 160 - nut 36 = 124
    (152, 0, 100, {"nut_on_thread"}),          # nut runs past the thread end at 180
])
def test_screw_nut_mate_checks(offset, angle, stroke, failing):
    built = build(screw_and_nut(offset, angle, stroke))
    assert built["ok"], built
    checks = {c["id"].split(":")[-1]: c for c in check(built["jobId"]) if c["id"].startswith("m:")}
    assert {"thread_match", "thread_phase", "nut_on_thread", "stroke_reachable"} <= set(checks)
    assert {k for k, c in checks.items() if c["status"] == "fail"} == failing
    shapes = {p.instance_id: p.shape for p in JOBS[built["jobId"]].placed}
    assert shapes["s"].is_valid and len(shapes["s"].solids()) == 1
    assert shapes["n"].is_valid and len(shapes["n"].solids()) == 1


@pytest.mark.parametrize("journal,status", [(17, "pass"), (15, "fail")])
def test_journal_must_equal_the_bearing_unit_bore(journal, status):
    spec = design([part("s", "trapezoidal_screw", thread="Tr24x5", length_mm=120, journal_diameter_mm=journal, journal_length_mm=30),
                   part("u", "bearing_unit", bore_diameter_mm=17)],
                  [coaxial("m", "s", "end_a", "u", "axis")])
    built = build(spec)
    assert built["ok"], built
    assert {c["id"]: c for c in check(built["jobId"])}["m:coaxial"]["status"] == status
