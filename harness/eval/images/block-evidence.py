"""Emit #143 relationship evidence for the block-sketch image case; reconcile.mjs gives the verdict.

The nominal design is the one the live image session built (block-sketch-design.json, captured
from job 8cb7ad8beda0 at 079f341). Pass --job to read a finished live job instead of rebuilding.
Controls change that design so it stays a valid solid with the wrong placement or no placement.
"""
import argparse
import json
from pathlib import Path

from build123d import import_step

from forgespec_geo.build import DATA_DIR, build, check

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('control', choices=['nominal', 'wrong-edge', 'missing-mate'])
parser.add_argument('--job', help='read this finished job (nominal only) instead of building')
args = parser.parse_args()


def solids(step):
    for solid in import_step(str(step)).solids():
        b = solid.bounding_box()
        yield b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z


def evidence_for(job):
    out = []
    folder = DATA_DIR / 'jobs' / job
    src = f'{job}/model.step'
    # The block is the largest solid; its extents come from the exported BRep, not from params.
    x0, y0, z0, x1, y1, z1 = max(solids(folder / 'model.step'), key=lambda b: (b[3]-b[0]) * (b[4]-b[1]) * (b[5]-b[2]))
    for name, value in (('block-length', x1-x0), ('block-width', y1-y0), ('block-height', z1-z0)):
        out.append(dict(requirementId=name, observed=round(value, 3), unit='mm', source=f'{src} largest solid extent'))
    report = json.loads((folder / 'report.json').read_text())
    screws = [n['positionMm'] for n in report['nodes'] if n['partId'] == 'screw']
    out.append(dict(requirementId='screw-count', observed=len(screws), unit='count', source=f'{job}/report.json screw nodes'))
    # Edge distance of each placed screw axis to the nearest end face and side face of the block.
    for i, (x, y, _) in enumerate(sorted(screws), 1):
        out.append(dict(requirementId=f'edge-x-{i}', observed=round(min(x-x0, x1-x), 3), unit='mm', source=f'{job}/report.json screw {i} vs {src}'))
        out.append(dict(requirementId=f'edge-y-{i}', observed=round(min(y-y0, y1-y), 3), unit='mm', source=f'{job}/report.json screw {i} vs {src}'))
    checks = {c['id']: c for c in check(job) or []}
    for key in ('m_screw:fit', 'assembly:interference'):
        if checks.get(key, {}).get('status') in ('pass', 'fail'):
            out.append(dict(requirementId=key, observed=checks[key]['status'], unit='status', source=f'{job}/check {key}'))
    return out


if args.job:
    if args.control != 'nominal':
        parser.error('--job reads a live build; controls always rebuild')
    job = args.job
else:
    design = json.loads((Path(__file__).with_name('block-sketch-design.json')).read_text())
    if args.control == 'wrong-edge':
        next(p for p in design['parts'][0]['params'] if p['name'] == 'edge_distance_mm')['value'] = 15
    elif args.control == 'missing-mate':
        design['assembly']['mates'] = []
    result = build(design)
    job = result['jobId'] if result['ok'] else None
evidence = evidence_for(job) if job else []
print(json.dumps({'caseId': 'block-sketch', 'evidence': evidence}, indent=2))
