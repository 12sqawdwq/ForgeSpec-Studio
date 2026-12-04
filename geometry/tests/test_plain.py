"""Plain bearings take the housing from JB/T 2560, the type B bush from JB/ZQ 4613 and spherical plain
bearings from GB/T 9163; the journal needs running clearance and the oil cup must reach the bore."""

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check

from test_assemblies import custom, design, gaps


def looked_up(r, pid="p"):
    return {p["name"]: p["value"] for p in next(x for x in r["design"]["parts"] if x["id"] == pid)["params"]}


def on_shaft(shaft_d=50, **params):
    return design([custom("p", "plain_bearing", **params), custom("s", "shaft", diameter_mm=shaft_d, length_mm=160)],
                  [("p", "p", 1), ("s", "s", 1)], [("s", "axis", "p", "axis", "coaxial", {})])


def test_hz050_with_its_bush_builds_with_clearance_and_an_open_oil_path():
    d = on_shaft(bore_diameter_mm=50)
    p = looked_up(analyze(d))
    # table 8-1-9 HZ050: h 50, H 100, L1 140, d2 M10x1; table 8-1-20 d 50: D 60, B4 75, d1 8
    assert [p[k] for k in ("size", "bush_outer_diameter_mm", "bush_wall_mm", "bush_length_mm", "oil_hole_mm", "centre_height_mm", "oil_cup_thread")] == \
        ["HZ050", 60, 5, 75, 8, 50, "M10x1"]
    out = build(d)
    c = next(c for c in check(out["jobId"]) if c["id"] == "m0:plain_bearing")
    assert out["ok"] and c["status"] == "pass" and "open" in c["message"]


def test_a_journal_larger_than_the_bore_fails_and_off_table_values_conflict():
    out = build(on_shaft(shaft_d=51, bore_diameter_mm=50))
    c = next(c for c in check(out["jobId"]) if c["id"] == "m0:plain_bearing")
    assert c["status"] == "fail" and "no running clearance" in c["message"]
    r = analyze(on_shaft(bore_diameter_mm=50, bush_length_mm=60))
    assert "p:bush_length_mm:conflict" in gaps(r)
    assert "p:bore_diameter_mm:conflict" in gaps(analyze(on_shaft(bore_diameter_mm=55)))


def test_matching_oil_cup_thread_contact_is_allowed_but_the_head_must_clear_the_housing():
    for offset, expected in ((0, 'pass'), (-2, 'fail')):
        spec = design([custom('p', 'plain_bearing', bore_diameter_mm=50), custom('c', 'lube_fitting', fitting='oil_cup', thread='M10x1')],
                      [('p', 'p', 1), ('c', 'c', 1)], [('p', 'oil_cup', 'c', 'axis', 'coaxial', {'offset': offset})])
        checks = check(build(spec)['jobId'])
        assert next(c for c in checks if c['id'] == 'assembly:interference')['status'] == expected


def test_spherical_plain_bearing_from_the_table():
    p = looked_up(analyze(design([custom("p", "spherical_plain_bearing", bearing="GE4E")], [("p", "p", 1)], [])))
    assert [p[k] for k in ("inner_diameter_mm", "outer_diameter_mm", "inner_width_mm", "outer_width_mm", "sphere_diameter_mm", "tilt_deg")] == [4, 12, 5, 3, 8, 16]
    assert "p:bearing:conflict" in gaps(analyze(design([custom("p", "spherical_plain_bearing", bearing="GE7E")], [("p", "p", 1)], [])))
