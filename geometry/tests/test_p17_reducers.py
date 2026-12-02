"""Independently probe the assembled solids, not just their declared mate frames."""

import pytest

from forgespec_geo.build import JOBS, build, check
from test_assemblies import load


@pytest.mark.parametrize("layout", ["spur", "worm"])
def test_fixed_reducer(layout):
    worm = layout == "worm"
    out = build(load("p17_" + layout))
    assert out["ok"] and not out["notes"], out.get("error") or out.get("notes")
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert all(c["status"] == "pass" for c in checks.values()), [c for c in checks.values() if c["status"] != "pass"]
    assert {
        "assembly:interference",
        "gear_mesh:mesh",
        "lip_fit:seal_bore_fit",
        "gauge_mount:thread_hole_size",
        "drain_mount:thread_hole_size",
    } <= checks.keys()
    job = JOBS[out["jobId"]]
    nodes = {p.node: p for p in job.placed}
    qty = {r["partId"]: r["qty"] for r in out["bom"]}
    n = 2 if worm else 4
    assert qty["bearings"] == qty["caps"] == qty["seals"] == n
    assert qty["bolts"] == 6 and qty["drain"] == qty["vent"] == qty["gauge"] == 1
    assert qty["wheel_keys"] == 2

    base, lid = (nodes[k].shape for k in ("base", "lid"))
    assert base.bounding_box().max.Z == pytest.approx(0, abs=1e-5)
    assert lid.bounding_box().min.Z == pytest.approx(0, abs=1e-5)
    # Both halves actually surround each outer ring: an oversized bore would also pass interference.
    radius = 40 if worm else 36
    for x in [0] if worm else [0, 125]:
        for y in (-31, 31):
            for sign, half in ((-1, base), (1, lid)):
                assert half.is_inside((x, y, sign * (radius + 0.1)))
                assert not half.is_inside((x, y, sign * (radius - 0.1)))
            ring = next(
                p.shape
                for p in job.placed
                if p.instance_id == "bearings"
                and abs(p.shape.bounding_box().center().X - x) < 0.01
                and p.shape.bounding_box().center().Y * y > 0
            )
            assert ring.bounding_box().size.X == pytest.approx(2 * radius, abs=0.001)
            assert abs(ring.bounding_box().center().Y) == pytest.approx(32 if worm else 31.5, abs=0.001)

    wheel = nodes["wheel"]
    driver = nodes["worm" if worm else "pinion"]
    assert (wheel.loc.position - driver.loc.position).length == pytest.approx(100 if worm else 125)
    axes = [p.loc.z_axis for p in (driver, wheel)]
    assert abs(axes[0].direction.dot(axes[1].direction)) == pytest.approx(0 if worm else 1, abs=1e-6)
    params = {p["id"]: {a["name"]: a["value"] for a in p["params"]} for p in out["design"]["parts"]}
    if worm:
        assert driver.loc.position.Z == pytest.approx(-100)
        assert params["wheel"]["teeth"] / params["worm"]["starts"] == 40
        assert qty["input_bearings"] == qty["input_caps"] == qty["input_seals"] == 2
    else:
        assert (params["pinion"]["teeth"], params["wheel"]["teeth"], params["wheel"]["module_mm"]) == (20, 80, 2.5)
        assert params["bearings"]["size"] == "6207" and params["bolts"]["size"] == "M12"
        assert qty["pinion_keys"] == 2

    # A 5 mm shaft slot and an 8 mm key project 3 mm above the shaft, inside the 3.3 mm hub slot.
    d, width = (40, 12) if worm else (35, 10)
    shaft = job.shapes["wheel_shaft"]
    for z in (100, 185):
        assert shaft.is_inside((d / 2 - 5.1, 0, z)) and not shaft.is_inside((d / 2 - 4.9, 0, z))
        assert shaft.is_inside((d / 2 - 4.9, width / 2 + 0.1, z))
    assert job.shapes["wheel_keys"].volume == pytest.approx(width * 8 * 20)
    assert not job.shapes["wheel"].is_inside((d / 2 + 3.2, 0, 0))
    assert job.shapes["wheel"].is_inside((d / 2 + 3.4, 0, 0))
    # Sight and drain have distinct through-ports, not accessories pasted onto an uncut wall.
    x, floor = (-65, -155) if worm else (-30, -145)
    for z in (floor + 47, floor + 19):
        assert not base.is_inside((x, -29, z + 7.9)) and base.is_inside((x, -29, z + 8.1))
    assert nodes["gauge"].shape.distance_to(base) == pytest.approx(0, abs=1e-5)
