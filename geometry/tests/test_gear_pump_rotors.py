import json
from math import cos, degrees, radians

import pytest
from build123d import Axis, Cylinder, GeomType, Pos, Rot, import_step

from forgespec_geo.build import DATA_DIR, build, check
from test_assemblies import load
from tools.pump_rotor_probe import probe


def test_external_pump_rotors_mesh_on_separate_shafts():
    out = build(load("gear_pump_rotors"))
    assert out["ok"] and not out["notes"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["gear_mesh:mesh"]["status"] == checks["assembly:interference"]["status"] == "pass"
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text())
    positions = {n["instanceId"]: n["positionMm"] for n in report["nodes"]}
    assert positions["driving"] == [0, 0, 0] and positions["driven"] == [36, 0, 0]
    assert positions["input"] == [0, 0, -30] and positions["idler"] == [36, 0, -30]
    assert {r["partId"]: r["qty"] for r in report["bom"]} == {"gear": 2, "input": 1, "idler": 1}
    assert probe(DATA_DIR / "jobs" / out["jobId"] / "model.step", 0.112)["travelExcluded"]


def test_external_pump_export_against_reference_dimensions():
    out = build(load("gear_pump"))
    assert out["ok"] and not out["notes"], out
    assert not [c for c in check(out["jobId"]) if c["status"] != "pass"]
    parts = import_step(DATA_DIR / "jobs" / out["jobId"] / "model.step").children
    assert len(parts) == 18 and all(len(p.solids()) == 1 for p in parts)

    def group(prefix):
        return [p for p in parts if p.label.startswith(prefix)]

    body, front, rear, drive, idler, seal = (
        group(n)[0]
        for n in (
            "Ported_body",
            "Shaft_cover",
            "Blind_cover",
            "Integral_drive",
            "Integral_idler",
            "GB/T_13871",
        )
    )
    shafts = [Axis((x, 0, 0), (0, 0, 1)) for x in (0, 36.16)]

    def cylinders(part, axis, radius):
        return [
            f
            for f in part.faces()
            if f.geom_type == GeomType.CYLINDER
            and abs(f.radius - radius) < 0.001
            and (
                f.axis_of_rotation.is_coaxial(axis, 0.001, 0.001)
                or f.axis_of_rotation.is_coaxial(-axis, 0.001, 0.001)
            )
        ]

    def overlap(a, b):
        return sum(s.volume for s in a.intersect(b) or [])

    for rotor, axis in zip((drive, idler), shafts, strict=True):
        assert cylinders(rotor, axis, 8) and len(cylinders(rotor, axis, 21)) == 12
        assert cylinders(body, axis, 21.12)
        for cover in (front, rear):
            assert cylinders(cover, axis, 11)
        bearings = [p for p in group("Plain_bearing") if cylinders(p, axis, 8.025) and cylinders(p, axis, 11)]
        assert sorted(p.center().Z for p in bearings) == pytest.approx([-17.05, 17.05], abs=0.001)
        tips = cylinders(rotor, axis, 21)[0].bounding_box()
        assert front.bounding_box().min.Z - tips.max.Z == pytest.approx(0.05, abs=0.001)
        assert tips.min.Z - rear.bounding_box().max.Z == pytest.approx(0.05, abs=0.001)
    assert (
        cylinders(front, shafts[0], 15) and cylinders(seal, shafts[0], 15) and cylinders(seal, shafts[0], 8)
    )
    assert (
        seal.bounding_box().min.Z,
        seal.bounding_box().max.Z,
        drive.bounding_box().max.Z,
    ) == pytest.approx((26, 33, 62), abs=0.001)
    assert not front.is_inside((0, 0, 32)) and front.is_inside((36.16, 0, 32)) and rear.is_inside((0, 0, -32))
    for sign in (-1, 1):
        assert all(not body.is_inside((18.08, sign * y, 0)) for y in range(7, 37))
        assert body.is_inside((18.08, sign * 30, 4.1))
        port = Pos(18.08, sign * 26, 0) * Rot(90, 0, 0) * Cylinder(3.99, 20)
        assert all(overlap(port, p) < 1e-6 for p in parts)

    screws = group("ISO_4762_M8x55")
    assert len(screws) == 6
    assert {(round(p.center().X), round(p.center().Y)) for p in screws} == {
        (x, y) for x in (-25, 6, 61) for y in (-26, 26)
    }
    for p in screws:
        x, y = p.center().X, p.center().Y
        axis = Axis((x, y, 0), (0, 0, 1))
        assert cylinders(front, axis, 4.5) and cylinders(body, axis, 4.5) and cylinders(rear, axis, 3.375)
        assert p.bounding_box().min.Z == pytest.approx(-22, abs=0.001)
        assert rear.is_inside((x, y, -28))
    pins = group("GB/T_117_6x60")
    assert len(pins) == 2
    for p, (x, y) in zip(sorted(pins, key=lambda p: p.center().X), ((-24, 12), (60, -12)), strict=True):
        assert (p.center().X, p.center().Y, p.bounding_box().min.Z) == pytest.approx((x, y, -28), abs=0.001)
        for layer, z in ((front, 28), (body, 0), (rear, -20)):
            r = 3 + (z + 28) / 100
            assert p.is_inside((x + r - 0.01, y, z)) and not layer.is_inside((x + r - 0.01, y, z))
            assert not p.is_inside((x + r + 0.01, y, z)) and layer.is_inside((x + r + 0.01, y, z))
            assert overlap(p.moved(Pos(X=0.2)), layer) > 0.1

    # Lock the drive and test both flanks. A disengaged pair also clears the lower bound
    # but cannot produce the upper-bound collision. Use the brief's pitch radius, not the tip.
    for phase in (0, 7.5, 15):
        fixed = drive.rotate(shafts[0], phase)
        for normal, free in ((0.10, True), (0.13, False)):
            for side in (-1, 1):
                angle = side * degrees(normal / (36 * cos(radians(20))))
                turned = idler.rotate(shafts[1], -phase + angle)
                vol = overlap(fixed, turned)
                assert vol < 1e-6 if free else vol > 0.001
                if not free:
                    assert overlap(fixed, turned.moved(Pos(X=20))) < 1e-6
