"""Emit offline #143 mounting evidence for the #144 relationship gate; no verdicts here."""
import json
import argparse
from math import hypot
from pathlib import Path

from forgespec_geo.build import DATA_DIR, build, check


fixture = Path(__file__).resolve().parents[3] / 'geometry/tests/fixtures/hub_mount_interface.json'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('control', choices=['nominal', 'wrong-pcd', 'missing-mate', 'missing-evidence'])
control = parser.parse_args().control
evidence = []
if control != 'missing-evidence':
    design = json.loads(fixture.read_text())
    if control == 'wrong-pcd':
        next(p for p in design['parts'][0]['params'] if p['name'] == 'bolt_circle_diameter_mm')['value'] = 100
    elif control == 'missing-mate':
        design['assembly']['mates'] = []
    result = build(design)
    if result['ok']:
        job = result['jobId']
        checks = {item['id']: item for item in check(job)}
        report = json.loads((DATA_DIR / 'jobs' / job / 'report.json').read_text())
        centres = [n['positionMm'] for n in report['nodes'] if n['partId'] == 'bolt']
        for i, radius in enumerate(sorted(hypot(x, y) for x, y, _ in centres), 1):
            evidence.append(dict(requirementId=f'radius-{i}', observed=radius, unit='mm', source=f'{job}/report.json bolt positions about the fixture Z axis'))
        for key in ('mount_joint:fit', 'mount_joint:count', 'assembly:interference'):
            if key in checks and checks[key]['status'] in ('pass', 'fail'):
                evidence.append(dict(requirementId=key, observed=checks[key]['status'], unit='status', source=f'{job}/check {key}'))
    evidence.append(dict(requirementId='axial-retention', missing='Need a bearing section and retention specification; the mounting face alone is insufficient.'))
print(json.dumps({'caseId': 'M7-hub-mount', 'evidence': evidence}, indent=2))
