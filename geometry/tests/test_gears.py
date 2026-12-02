"""Gear families and the mesh mate: pairs placed by mesh sit at the nominal centre distance, in
phase, and pass the interference and mesh checks; a wrong pair fails the mesh check."""

import json
import math

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import DATA_DIR, build, check
from forgespec_geo.gears import min_backlash, module_options


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def design(parts, instances, mates):
    return {"name": "gears", "assembly": {"id": "asm", "name": "gears", "instances": [{"id": i, "partId": p, "qty": 1} for i, p in instances],
                                          "mates": [{"id": f"m{n}", "a": {"instanceId": a, "interface": "pitch"},
                                                     "b": {"instanceId": b, "interface": "pitch"}, "type": t, **kw}
                                                    for n, (a, b, t, kw) in enumerate(mates)]},
            "parts": parts}


def built(d):
    r = analyze(d)
    assert r["errors"] == [], r["errors"]
    out = build(d)
    assert out["ok"] and out["notes"] == [], out
    checks = check(out["jobId"])
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text(encoding="utf-8"))
    return checks, {n["node"]: n["positionMm"] for n in report["nodes"]}


def failing(checks):
    return [c for c in checks if c["status"] == "fail"]


def test_spur_pair_meshes_at_the_standard_centre_distance():
    d = design([custom("g20", "spur_gear", module_mm=2, teeth=20, face_width_mm=20),
                custom("g50", "spur_gear", module_mm=2, teeth=50, face_width_mm=20)],
               [("pinion", "g20"), ("wheel", "g50")], [("pinion", "wheel", "mesh", {"angle": 30})])
    checks, pos = built(d)
    assert failing(checks) == []
    assert math.dist(pos["pinion"], pos["wheel"]) == pytest.approx(70, abs=1e-3)  # m (z1 + z2) / 2
    mesh = next(c for c in checks if c["id"] == "m0:mesh")
    assert "centre distance 70" in mesh["message"] and f"{min_backlash(2, 70):.3f}" in mesh["message"]


def test_ngw_planetary_meshes_sun_planets_and_ring_at_once():
    # z_sun + 2 z_planet = z_ring and (z_sun + z_ring) / 3 is whole: three planets at 120 deg fit.
    parts = [custom("sun", "spur_gear", module_mm=1.5, teeth=18, face_width_mm=15),
             custom("planet", "spur_gear", module_mm=1.5, teeth=27, face_width_mm=15),
             custom("ring", "internal_gear", module_mm=1.5, teeth=72, face_width_mm=15)]
    planets = [f"p{k}" for k in range(3)]
    mates = [("sun", p, "mesh", {"angle": 120 * k}) for k, p in enumerate(planets)]
    mates += [("sun", "ring", "coaxial", {})] + [(p, "ring", "mesh", {}) for p in planets]
    checks, pos = built(design(parts, [("sun", "sun"), *[(p, "planet") for p in planets], ("ring", "ring")], mates))
    assert failing(checks) == []
    assert all(math.dist(pos["sun"], pos[p]) == pytest.approx(33.75, abs=1e-3) for p in planets)  # 1.5 (18 + 27) / 2
    assert len([c for c in checks if c["id"].endswith(":mesh") and c["status"] == "pass"]) == 6


def test_worm_below_its_wheel():
    d = design([custom("wheel", "worm_wheel", module_mm=4, teeth=40, face_width_mm=30),
                custom("worm", "worm", module_mm=4, length_mm=60)],
               [("wheel", "wheel"), ("worm", "worm")], [("wheel", "worm", "mesh", {"angle": 270})])
    checks, pos = built(d)
    assert failing(checks) == []
    assert pos["worm"][1] == pytest.approx(-(80 + 20), abs=1e-3)  # below: centre distance (m z + m q) / 2


def test_rack_and_pinion():
    d = design([custom("rack", "rack", module_mm=2, teeth=40, face_width_mm=20),
                custom("pinion", "spur_gear", module_mm=2, teeth=25, face_width_mm=20)],
               [("rack", "rack"), ("pinion", "pinion")], [("rack", "pinion", "mesh", {})])
    checks, pos = built(d)
    assert failing(checks) == []
    assert pos["pinion"][1] - pos["rack"][1] == pytest.approx(25, abs=1e-3)  # pitch radius above the pitch line


def test_rack_fixed_by_m6_screws_from_below():
    from test_assemblies import custom as c, design as d, std, gaps

    rack = dict(module_mm=2, teeth=80, face_width_mm=20, height_mm=20, screw_size="M6")
    spec = d([c("rack", "rack", **rack), c("pinion", "spur_gear", module_mm=2, teeth=25, face_width_mm=20), std("screw", "ISO 4762", "M6x10")],
             [("rack", "rack", 1), ("pinion", "pinion", 1), ("screw", "screw", 5)],
             [("rack", "pitch", "pinion", "pitch", "mesh", {}), ("screw", "thread", "rack", "holes", "fastened", {})])
    p = {x["name"]: x["value"] for x in analyze(spec)["design"]["parts"][0]["params"]}
    assert (p["hole_count"], p["hole_depth_mm"]) == (5, 9)  # 502.7 mm at 100 mm; 1.5 x 6
    out = build(spec)
    assert out["ok"] and failing(check(out["jobId"])) == []
    low = d([c("rack", "rack", **{k: x for k, x in rack.items() if k != "height_mm"})], [("rack", "rack", 1)], [])
    assert "rack:height_mm:conflict" in gaps(analyze(low))  # 3 m = 6 mm leaves no room under the roots


def test_bevel_pair_crosses_at_90_degrees():
    d = design([custom("b20", "bevel_gear", module_mm=3, teeth=20, face_width_mm=15, mate_teeth=40),
                custom("b40", "bevel_gear", module_mm=3, teeth=40, face_width_mm=15, mate_teeth=20)],
               [("pinion", "b20"), ("gear", "b40")], [("pinion", "gear", "mesh", {})])
    checks, _ = built(d)
    # back-cone teeth: nominal teeth touch without the overlap allowance the lofted form needed
    assert failing(checks) == [] and [c for c in checks if c["status"] == "warn" and "bevel" in c["message"]] == []
    off = design([custom("b", "bevel_gear", module_mm=2.4, teeth=20, face_width_mm=10, mate_teeth=40)], [("b", "b")], [])
    assert [g["id"] for g in analyze(off)["gaps"] if g["required"]] == ["b:module_mm:conflict"]  # not in GB/T 12368


def test_gears_with_different_modules_fail_the_mesh_check():
    d = design([custom("a", "spur_gear", module_mm=2, teeth=20, face_width_mm=20),
                custom("b", "spur_gear", module_mm=2.5, teeth=40, face_width_mm=20)],
               [("a", "a"), ("b", "b")], [("a", "b", "mesh", {})])
    checks, _ = built(d)
    assert [c["id"] for c in failing(checks) if c["id"].endswith(":mesh")] == ["m0:mesh"]


def test_module_options_come_from_the_first_series_of_gbt1357():
    opts = module_options({"module_mm": 2.2})
    assert [v for _, v, _ in opts][:2] == ["2", "2.5"] and opts[0][2] is True
    assert "2.25" not in [v for _, v, _ in opts]  # second series
