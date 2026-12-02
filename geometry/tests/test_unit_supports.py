"""Buildable interfaces of A-hub-bearing-unit and A-spindle-unit, not complete units."""

import json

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
