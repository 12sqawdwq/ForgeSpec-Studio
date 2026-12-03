"""Emit #143 relationship evidence for block-sketch without the harness; reconcile.mjs gives the verdict.

Uses the same probes and geometry measurement as a live session's build.acceptanceEvidence. The nominal
design is the one the live image session built (block-sketch-design.json, job 8cb7ad8beda0 at 079f341).
Controls change it so it stays a valid solid with the wrong placement, or loses its locating mate.
"""
import argparse
import json
from pathlib import Path

from forgespec_geo.acceptance import measure
from forgespec_geo.build import build, check

here = Path(__file__).parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('control', choices=['nominal', 'wrong-edge', 'missing-mate'])
args = parser.parse_args()

case = next(c for c in json.loads((here / 'cases.json').read_text()) if c['id'] == 'block-sketch')
probes = [dict(requirementId=r['id'], measure=r['measure']) for r in case['requirements']]
design = json.loads((here / 'block-sketch-design.json').read_text())
if args.control == 'wrong-edge':
    next(p for p in design['parts'][0]['params'] if p['name'] == 'edge_distance_mm')['value'] = 15
elif args.control == 'missing-mate':
    design['assembly']['mates'] = []
result = build(design)
evidence = []
if result['ok']:
    check(result['jobId'])
    evidence = measure(result['jobId'], probes)
print(json.dumps({'caseId': 'block-sketch', 'evidence': evidence}, indent=2))
