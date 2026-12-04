"""Replay reviewed observations through production /analyze without a model, network or OCR."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgespec_geo.scale_check import verify
from forgespec_geo.server import app


ROOT = Path(__file__).parent
CASES = json.loads((ROOT / 'regression.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=[c['id'] for c in CASES])
def test_reviewed_image_and_opposite(case):
    for example in (case, case['opposite']):
        f = example['fixture']
        with Image.open(ROOT / f['image']) as image:
            width, height = image.size
        obs = {'kind': f['kind'], 'width': width, 'height': height, 'view': {'value': 'top'},
               'texts': f.get('texts') or ([f['textOnly']] if 'textOnly' in f else []),
               'scaleRefs': [dict(f['scale'])] if 'scale' in f else []}
        if case['id'] == 'photo-caliper-printed-scale':
            # Synthetic target interval shared by both scale controls; not a live feature detection.
            obs['features'] = [{'box': [847, 296, 1253, 308], 'axis': 'x',
                                'edgeCheck': {'ok': True, 'ends': [847, 1253]}}]
        # The harness checks photographed rulers against the original image right after observation.
        for ref, result in zip(obs['scaleRefs'], verify((ROOT / f['image']).read_bytes(), obs)):
            if result is not None:
                ref['check'] = result
        param = {'name': 'diameter_mm', 'source': 'missing', 'evidence': [
            {'imageId': 'view', 'box': f['box'], 'axis': f['axis']}]}
        design = {'parts': [{'id': 'p', 'name': 'span probe', 'kind': 'custom', 'family': 'shaft', 'params': [param]}],
                  'assembly': {'instances': [{'id': 'i', 'partId': 'p'}]}}
        response = TestClient(app).post('/analyze', json={'design': design, 'images': [{'id': 'view', 'observation': obs}]})
        response.raise_for_status()
        result = response.json()
        p = next(p for p in result['design']['parts'][0]['params'] if p['name'] == 'diameter_mm')
        if 'truthMm' not in f:
            measurement = p.get('measurement') or {}
            assert p['source'] == 'missing' and not measurement.get('samples'), example['expected']
            if 'rejected' in f:
                assert f['rejected'] in ' '.join(measurement['rejected']), example['expected']
            continue
        sample, = p['measurement']['samples']
        assert abs(sample['valueMm'] - f['truthMm']) <= f['toleranceMm'], example['expected']
        assert sample['box'] == f['box'] and sample['scaleBox'] == f['scale']['box']
        assert sample['axis'] == f['axis'] and sample['scaleAxis'] == f['scale']['axis']
        assert sample['uncertaintyMm'] > 0 and sample['lowConfidence'] == ('requiredRule' in f)
        rules = [g.get('ruleId') for g in result['gaps'] if g['required']]
        if 'requiredRule' in f:
            assert f['requiredRule'] in rules
        else:
            assert not any(str(rule).startswith('survey.') for rule in rules)
