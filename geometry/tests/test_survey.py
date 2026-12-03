import copy

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build
from forgespec_geo.server import app


def view(image_id, mm, *, pixels_per_mm=10, vertical=False, kind='drawing', reference='stated_dimension'):
    """Draw two separate masks from physical truth, then read their pixel bounds, not a computed ratio."""
    masks = []
    for length in (10, mm):
        mask = Image.new('1', (1000, 800))
        extent = round(length * pixels_per_mm)
        w, h = (13, extent) if vertical else (extent, 17)
        ImageDraw.Draw(mask).rectangle((11, 19, 10 + w, 18 + h), fill=1)
        masks.append(mask.getbbox())
    axis = 'y' if vertical else 'x'
    ref = {'box': masks[0], 'axis': axis, 'kind': reference, 'lengthMm': 10, 'description': '10 mm span'}
    image = {'id': image_id, 'observation': {'kind': kind, 'view': {'value': 'side' if vertical else 'top'},
             'width': 1000, 'height': 800, 'scaleRefs': [ref]}}
    return image, {'imageId': image_id, 'box': masks[1], 'axis': axis}


def design(name, observations, family='plate', **stated):
    params = [{'name': n, 'source': 'user', 'value': v} for n, v in stated.items()]
    params.append({'name': name, 'source': 'missing', 'evidence': [e for _, e in observations]})
    return {'parts': [{'id': 'p', 'name': family, 'kind': 'custom', 'family': family, 'params': params}],
            'assembly': {'instances': [{'id': 'i', 'partId': 'p'}]}}


def param(result, name):
    return next(p for p in result['design']['parts'][0]['params'] if p['name'] == name)


def test_two_projections_keep_scale_and_bounds_through_reanalysis_and_build():
    views = [view('top', 37.4), view('front', 37.4, vertical=True, pixels_per_mm=12, reference='standard_part')]
    ref = views[1][0]['observation']['scaleRefs'][0]
    ref.update(standard='ISO 4017', designation='M6', field='width_across_flats', lengthMm=999)
    d = design('length_mm', views, width_mm=19, thickness_mm=7)
    images = [i for i, _ in views]
    result = analyze(d, images)
    p = param(result, 'length_mm')
    assert p['source'] == 'measured' and result['ready']
    assert abs(p['value'] - 37.4) <= p['measurement']['uncertaintyMm'] < .5
    assert [s['lengthMm'] for s in p['measurement']['samples']] == [10, 10]
    for again in (analyze(result['design']), analyze(result['design'], images), analyze(result['design'], images[:1])):
        assert param(again, 'length_mm') == p
    built = build(result['design'])
    assert built['ok'] and param(built, 'length_mm') == p
    assert built['bboxMm'] == pytest.approx([37.4, 19, 7], abs=.1)


@pytest.mark.parametrize('second,issue', [(view('other', 45), 'survey.conflict'),
                                         (view('photo', 37.4, kind='photo'), 'survey.uncertain'),
                                         (view('coarse', 37.4, pixels_per_mm=1), 'survey.uncertain')])
def test_required_survey_gap_blocks_build_until_a_user_dimension_settles_it(second, issue):
    views = [second] if second[0]['id'] == 'coarse' else [view('top', 37.4), second]
    result = analyze(design('length_mm', views, width_mm=19, thickness_mm=7), [i for i, _ in views])
    blocked = build(result['design'])
    assert not blocked['ok'] and any(g['ruleId'] == issue for g in blocked['gaps'])
    p = param(result, 'length_mm')
    if second[0]['observation']['kind'] == 'photo':
        # No plane basis: the photo's sample is offered for confirmation, never written as a measured value.
        assert p.get('value') is None and p['source'] == 'missing' and len(p['measurement']['samples']) == 2
        question = next(q for q in result['questions'] if q['gapIds'] == ['p:length_mm:conflict'])
        assert '37.4' in [o['value'][:4] for o in question['options']]
    p.update(source='user', value=41.3)
    settled = analyze(result['design'], [i for i, _ in views])
    assert settled['ready'] and param(settled, 'length_mm')['value'] == 41.3


def test_new_view_refreshes_only_named_parts_and_retains_older_samples():
    client = TestClient(app)
    top = view('top', 37.4)
    d = design('length_mm', [top], width_mm=19, thickness_mm=7)
    d['parts'].append({**copy.deepcopy(d['parts'][0]), 'id': 'other'})
    d['assembly']['instances'].append({'partId': 'other', 'id': 'j'})
    d['assembly']['mates'] = [{'id': 'stack', 'type': 'coincident', 'a': {'instanceId': 'i', 'interface': 'top'},
                               'b': {'instanceId': 'j', 'interface': 'bottom'}}]
    d = client.post('/analyze', json={'design': d, 'images': [top[0]]}).json()['design']
    detail, region = view('detail', 44, vertical=True)
    for part in d['parts']:
        next(p for p in part['params'] if p['name'] == 'length_mm')['evidence'].append(region)
    r = client.post('/analyze', json={'design': d, 'images': [detail], 'affectedPartIds': ['other']}).json()
    assert [(g['partId'], g.get('ruleId')) for g in r['gaps'] if g['required']] == [('other', 'survey.conflict')]
    lengths = [next(p for p in part['params'] if p['name'] == 'length_mm') for part in r['design']['parts']]
    assert [[s['imageId'] for s in p['measurement']['samples']] for p in lengths] == [['top'], ['top', 'detail']]


def test_unknown_scale_never_becomes_measured_and_user_values_survive_estimation():
    i, e = view('photo', 19, kind='photo', reference='standard_part')
    d = design('width_mm', [(i, e)], length_mm=137, thickness_mm=17)
    p = param(analyze(d, [i]), 'width_mm')
    assert p['source'] == 'missing' and 'measurement' not in p
    r = analyze({**d, 'estimated': True}, [i])
    assert param(r, 'width_mm')['source'] == 'default' and param(r, 'length_mm')['value'] == 137


@pytest.mark.parametrize('family,name,mm,stated,expected', [
    ('spur_gear', 'module_mm', 2.03, {'teeth': 24}, {'module_mm': 2}),
    ('sprocket', 'pitch_mm', 9.54, {'teeth': 21}, {'chain_number': '06B', 'pitch_mm': 9.525}),
    ('sprocket', 'pitch_mm', 12.69, {'teeth': 21}, {'chain_number': None, 'pitch_mm': 12.7}),
    ('plate', 'clearance_diameter_mm', 6.64, {'hole_pattern': 'corners'}, {'hole_size': 'M6', 'clearance_diameter_mm': 6.6}),
    ('plate', 'clearance_diameter_mm', 6.64, {'hole_pattern': 'corners', 'hole_size': 'M8'}, {'clearance_diameter_mm': 9}),
    ('plate', 'length_mm', 50.1, {}, {'length_mm': 50}),
])
def test_only_unique_standard_and_preferred_sizes_snap(family, name, mm, stated, expected):
    i, e = view('photo', mm, kind='photo', reference='ruler')
    i['observation']['scaleRefs'][0]['planar'] = True
    r = analyze(design(name, [(i, e)], family, **stated), [i])
    for result in [r, analyze(r['design'])]:
        for key, value in expected.items():
            p = param(result, key)
            assert p.get('value') == value
            if value is not None:
                # Once 06B is identified, pitch is the authoritative table lookup, not a pixel estimate.
                source = 'standard' if key == 'pitch_mm' and expected.get('chain_number') else 'derived'
                assert p['source'] == source and p['rule']
