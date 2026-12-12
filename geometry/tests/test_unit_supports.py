"""Fixed reference units and the earlier, independent interface fixtures."""

import json
import math

import pytest
from build123d import GeomType, import_step
from OCP.BRepAdaptor import BRepAdaptor_Surface

from forgespec_geo.build import DATA_DIR, build, check
from test_assemblies import load


def built(name):
    out = build(load(name))
    assert out['ok'] and not out['notes'], out
    checks = {c['id']: c for c in check(out['jobId'])}
    assert checks['assembly:interference']['status'] == 'pass'
    assert all(c['status'] == 'pass' for c in checks.values()), checks
    report = json.loads((DATA_DIR / 'jobs' / out['jobId'] / 'report.json').read_text())
    return checks, report


def test_hub_knuckle_side_pattern():
    checks, report = built('hub_mount_interface')
    assert checks['mount_joint:fit']['status'] == checks['mount_joint:count']['status'] == 'pass'
    screws = [n for n in report['nodes'] if n['partId'] == 'bolt']
    assert len(screws) == 4
    assert {tuple(n['positionMm']) for n in screws} == {(60, 0, 12), (-60, 0, 12), (0, 60, 12), (0, -60, 12)}


def test_spindle_front_pair_seats_within_journal():
    checks, report = built('spindle_front_support')
    assert '7010C pair back_to_back on Ø50: load centre span 43.4' in checks['front_seat:arrangement']['message']
    positions = {n['instanceId']: n['positionMm'] for n in report['nodes']}
    assert positions['journal'] == [0, 0, 0] and positions['bearings'] == [0, 0, 20]


def unit_step(name):
    out = build(load(name))
    assert out['ok'] and not out['notes'], out
    checks = check(out['jobId'])
    assert checks and all(c['status'] == 'pass' for c in checks), checks
    return import_step(DATA_DIR / 'jobs' / out['jobId'] / 'model.step').children


def groove_normals(part, ball_radius, pitch_radius, rows):
    slopes = {}
    for face in part.faces():
        if face.geom_type != GeomType.TORUS:
            continue
        t = BRepAdaptor_Surface(face.wrapped).Torus()
        if abs(t.MinorRadius() - ball_radius - 0.2) > 0.001:
            continue
        z = t.Location().Z()
        row = min(rows, key=lambda r: abs(z - r))
        dr = t.MajorRadius() - pitch_radius
        assert math.hypot(dr, z - row) == pytest.approx(0.2)
        slopes[(row, dr > 0)] = (row, round(math.degrees(math.atan((z - row) / dr))))
    return sorted(slopes.values())


def test_spindle_unit_step():
    parts = unit_step('spindle_unit')
    pack, = [p for p in parts if '7010' in p.label]
    rear, = [p for p in parts if 'NN3008' in p.label]
    pulley, = [p for p in parts if 'timing_pulley' in p.label]
    screws = [p for p in parts if 'M5x12' in p.label and p.bounding_box().max.Z > 125]
    assert len(screws) == 4
    assert all(pulley.distance_to(p) > 3 for p in screws)
    assert groove_normals(pack, 4, 32.5, [8, 34]) == [(8, 15)] * 2 + [(34, -15)] * 2
    assert sum(f.geom_type == GeomType.SPHERE for f in pack.faces()) == 36
    rollers = [s for s in rear.solids() if s.bounding_box().size.Z < 10]
    assert sorted(round(s.center().Z, 1) for s in rollers) == [105.5] * 18 + [115.5] * 18
    key, = [p for p in parts if 'spindle_key' in p.label]
    assert key.is_inside((12, 0, 144)) and key.is_inside((17, 0, 144))
    collet, = [p for p in parts if 'spindle_collet' in p.label]
    assert collet.is_inside((7, 7, -22)) and not collet.is_inside((9, 0, -22))
    assert [collet.is_inside((4.7, 0, z)) for z in (168, 168.75, 169.5)] == [False, True, False]


def test_hub_unit_step():
    parts = unit_step('hub_unit')
    outer, = [p for p in parts if 'unit_outer' in p.label]
    assert groove_normals(outer, 5, 35, [5, 19]) == [(5, -30), (19, 30)]
    balls, = [p for p in parts if 'unit_balls' in p.label]
    assert sorted(round(s.center().Z) for s in balls.solids()) == [5] * 15 + [19] * 15
    studs = [p for p in parts if 'unit_stud' in p.label]
    screws = [p for p in parts if 'M12x35' in p.label]
    assert len(studs) == 5 and len(screws) == 4
    for group, radius, z in [(studs, 55, 72), (screws, 60, 20)]:
        # Workaround: OCCT can classify a distant point as inside a threaded solid.
        bounds = [(p, p.bounding_box()) for p in group]
        for i in range(len(group)):
            angle = i * math.tau / len(group)
            x, y = radius * math.cos(angle), radius * math.sin(angle)
            assert sum(p.is_inside((x, y, z)) for p, box in bounds
                       if box.min.X <= x <= box.max.X and box.min.Y <= y <= box.max.Y) == 1
    stud, = [p for p in studs if p.is_inside((55, 0, 65))]
    assert [stud.is_inside((60.7, 0, z)) for z in (55, 55.75, 56.5)] == [False, True, False]
    encoder, = [p for p in parts if 'unit_encoder' in p.label]
    for i in range(64):
        assert encoder.is_inside((36 * math.cos(i * math.pi / 32), 36 * math.sin(i * math.pi / 32), 11)) == bool(i % 2)
    seals = [p for p in parts if 'seal' in p.label]
    assert sorted(round(p.bounding_box().min.Z) for p in seals) == [-7, 29]


def test_superseded_unit_dimensions_are_rejected():
    spindle = load('spindle_unit')
    pulley = next(p for p in spindle['parts'] if p['id'] == 'pulley')
    next(v for v in pulley['params'] if v['name'] == 'teeth')['value'] = 36
    result = build(spindle)
    clash, = [c for c in check(result['jobId']) if c['id'] == 'assembly:interference']
    assert clash['status'] == 'fail'
    assert all(f'pulley ∩ tail_bolts#{i}' in clash['message'] for i in range(1, 5))
    hub = load('hub_unit')
    next(p for p in hub['parts'] if p['id'] == 'mount')['standard']['designation'] = 'M12x30'
    assert any(g['id'] == 'mount:length_mm:conflict' for g in build(hub)['gaps'])
