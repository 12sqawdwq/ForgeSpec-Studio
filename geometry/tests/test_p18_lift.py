import pytest
from build123d import Axis, GeomType, Pos, import_step

from forgespec_geo.build import DATA_DIR, build, check
from test_assemblies import load


def test_twin_lift_drive_and_stroke():
    out = build(load("p18_lift"))
    assert out["ok"] and not out["notes"], out
    checks = check(out["jobId"])
    assert all(c["status"] == "pass" for c in checks), checks
    parts = import_step(DATA_DIR / "jobs" / out["jobId"] / "model.step").children
    assert len(parts) == 19 and all(len(p.solids()) == 1 for p in parts)
    table, = [p for p in parts if "platform" in p.label]
    shaft, = [p for p in parts if "two-worm" in p.label or "two_worm" in p.label]
    bed, = [p for p in parts if "Common_bed" in p.label]
    box = table.bounding_box()
    assert (box.size.X, box.size.Y, box.min.Z) == pytest.approx((400, 400, 50), abs=.001)
    wheels = sorted((p for p in parts if "threaded_wheel" in p.label), key=lambda p: p.center().Y)
    screws = sorted((p for p in parts if "Translating_screw" in p.label), key=lambda p: p.center().Y)
    assert len(wheels) == len(screws) == 2

    def overlap(a, b):
        return sum(s.volume for s in a.intersect(b) or [])

    worm_axis = Axis((50.3, 0, 0), (0, -1, 0))
    for wheel, screw, y in zip(wheels, screws, (-110, 110), strict=True):
        axis = Axis((0, y, 0), (0, 0, 1))
        # Inspect the actual output journal and blind platform seat, not their mate declarations.
        for part in (screw, table):
            assert any(f.geom_type == GeomType.CYLINDER and abs(f.radius - 7.5) < .001
                       and f.axis_of_rotation.is_coaxial(axis, .001, .001) for f in part.faces())
        assert screw.bounding_box().max.Z == pytest.approx(box.min.Z + 6, abs=.001)
        assert bed.is_inside((20, y, -7.6)) and wheel.is_inside((20, y, -7.4))
        # A quarter turn past ten negative input revolutions: both wheels follow at 40:1.
        moved = shaft.rotate(worm_axis, -90)
        driven = wheel.rotate(axis, -92.25)
        assert overlap(moved, driven) < 1e-4
        assert overlap(driven, screw.moved(Pos(Z=1.025))) < 1e-4
        assert overlap(moved, wheel.rotate(axis, 92.25)) > 1
        assert overlap(driven, screw.moved(Pos(Z=-1.025))) > 1
        # Six output revolutions (240 input turns) raise each screw and its seat by 24 mm.
        raised = screw.moved(Pos(Z=24))
        assert overlap(wheel, raised) < 1e-4 and overlap(table.moved(Pos(Z=24)), raised) < 1e-4
        assert overlap(table, raised) > 1
