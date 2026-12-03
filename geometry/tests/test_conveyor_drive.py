import pytest
from build123d import Axis, GeomType, Pos, import_step

from forgespec_geo.build import DATA_DIR, build, check
from test_assemblies import load


def test_conveyor_drive_step():
    out = build(load("conveyor_drive"))
    assert out["ok"] and not out["notes"], out
    assert not [c for c in check(out["jobId"]) if c["status"] != "pass"]
    parts = import_step(DATA_DIR / "jobs" / out["jobId"] / "model.step").children

    def one(prefix):
        (part,) = [p for p in parts if p.label.startswith(prefix)]
        return part

    motor, pin, low, counter, high, sleeve, drum = map(
        one,
        (
            "B3",
            "LT6",
            "Input_pinion",
            "Compound_counter",
            "Output_gearshaft",
            "Internally_toothed",
            "Drive_drum",
        ),
    )
    axes = [Axis((0, y, 132), (1, 0, 0)) for y in (0, 100.15, 250.3)]

    def coaxial(part, axis, r):
        return any(
            f.geom_type == GeomType.CYLINDER
            and abs(f.radius - r) < 0.001
            and f.axis_of_rotation.is_coaxial(axis, 0.001, 0.001)
            for f in part.faces()
        )

    for body, axis, radius in (
        (motor, 0, 19),
        (pin, 0, 19),
        (low, 0, 19),
        (counter, 1, 16),
        (high, 2, 24),
        (sleeve, 2, 52),
        (drum, 2, 250),
    ):
        assert coaxial(body, axes[axis], radius)
    assert not coaxial(drum.moved(Pos(Y=1)), axes[2], 250)
    assert drum.bounding_box().size.Z == pytest.approx(500, abs=0.001)
    # Count the cylindrical tip lands at each mesh station, excluding shaft collars.
    for body, x, radius, teeth in (
        (low, 225, 22, 20),
        (counter, 225, 82, 80),
        (counter, 286, 27.5, 20),
        (high, 286, 127.5, 100),
    ):
        assert (
            sum(
                1
                for f in body.faces()
                if f.geom_type == GeomType.CYLINDER
                and abs(f.radius - radius) < 0.001
                and f.bounding_box().min.X < x < f.bounding_box().max.X
            )
            == teeth
        )

    # Each M10 head bears on a 12 mm foot/flange, leaving 18 mm below the split.
    bolts = [p for p in parts if p.label.startswith("ISO_4762_M10x30")]
    expected = {(x, y, -18) for x in (-89, -229) for y in (-108, 108)}
    expected |= {(x, y, 114) for x in (205, 308) for y in (-55, 397)}
    expected |= {(x, y, 114) for x in (452, 890) for y in (204.3, 296.3)}
    assert len(bolts) == 12
    assert {
        (round(b.center().X, 1), round(b.center().Y, 1), round(b.bounding_box().min.Z, 1)) for b in bolts
    } == expected
    bed = one("Welded_skid")
    for x, y, tip in expected:
        assert not bed.is_inside((x, y, tip + 2))
        assert bed.is_inside((x + 5, y, tip + 2))

    def overlap(a, b):
        return sum(s.volume for s in a.intersect(b) or [])

    # Correct tooth phase clears. Locking the driven shaft at the same input angle cannot.
    for a, b, i, angle, driven in [(low, counter, 0, 9, -2.25), (counter, high, 1, 9, -1.8)]:
        turned = a.rotate(axes[i], angle)
        assert overlap(turned, b.rotate(axes[i + 1], driven)) < 0.01
        assert overlap(turned, b) > 10
    for hub in (high, drum):
        assert overlap(sleeve.rotate(axes[2], 9), hub) > 10
    keys = sorted((p for p in parts if p.label.startswith("Parallel_key")), key=lambda p: p.center().X)
    assert len(keys) == 2
    for key, shaft in zip(keys, (motor, low), strict=True):
        assert overlap(key.rotate(axes[0], 15), pin) > 1
        assert overlap(key.rotate(axes[0], 15), shaft) > 1
