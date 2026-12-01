"""Bearing pairs take the bearing, load centre a, shoulder diameters, lock nut and tab washer from
GB/T 297 / 292, 812 and 858; the load centres spread for back-to-back and close up for face-to-face."""

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check

from test_assemblies import custom, design, gaps


def looked_up(r, pid="p"):
    return {p["name"]: p["value"] for p in next(x for x in r["design"]["parts"] if x["id"] == pid)["params"]}


def pair_on_shaft(shaft_d=40, **params):
    return design([custom("p", "bearing_pair", **params), custom("s", "shaft", diameter_mm=shaft_d, length_mm=150)],
                  [("s", "s", 1), ("p", "p", 1)], [("p", "axis", "s", "axis", "coaxial", {})])


def test_tapered_pair_face_to_face_brings_the_load_centres_together():
    # table 8-2-99: 30208 T 19.75, a 16.9 -> X span 2 x 19.75 - 2 x 16.9 = 5.7, O span 2 x 16.9 = 33.8
    x = looked_up(analyze(pair_on_shaft(bearing="30208", arrangement="face_to_face")))
    o = looked_up(analyze(pair_on_shaft(bearing="30208", arrangement="back_to_back")))
    assert (x["width_mm"], x["load_centre_mm"], x["load_centre_span_mm"], o["load_centre_span_mm"]) == (19.75, 16.9, 5.7, 33.8)
    assert (x["shaft_shoulder_mm"], x["housing_shoulder_mm"]) == (47, 73)


def test_spindle_pair_with_spacer_and_lock_nut_builds_and_checks():
    d = pair_on_shaft(bearing="7008C", arrangement="back_to_back", spacer_mm=10, lock_nut="yes")
    p = looked_up(analyze(d))
    # 7008C B 15, a 14.7; GB/T 812 M40x1.5: dk 58, m 10; GB/T 858 size 40: S 1.5
    assert [p[k] for k in ("lock_nut_size", "tab_washer", "nut_outer_diameter_mm", "load_centre_span_mm", "length_mm")] == \
        ["GB/T 812 M40x1.5", "GB/T 858 40", 58, 39.4, 2 * 15 + 10 + 1.5 + 10]
    out = build(d)
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert out["ok"] and checks["m0:arrangement"]["status"] == "pass" and "span 39.4" in checks["m0:arrangement"]["message"]


def test_a_shaft_that_is_not_the_bore_fails_and_an_unknown_bearing_is_a_conflict():
    out = build(pair_on_shaft(shaft_d=45, bearing="30208", arrangement="face_to_face"))
    c = next(c for c in check(out["jobId"]) if c["id"] == "m0:arrangement")
    assert c["status"] == "fail" and "shaft Ø45 != bearing bore d 40" in c["message"]
    r = analyze(pair_on_shaft(bearing="30209X"))
    assert "p:bearing:conflict" in gaps(r)
