"""Counterfactual observations on the same regular graduated strip (no model or OCR)."""

import numpy as np
import pytest

from forgespec_geo.scale_check import check


def strip():
    image = np.full((260, 205), 220.)
    for station in range(-1, 22):
        y = 30 + 10 * station
        tip = 143 if station % 10 == 0 else 126 if station % 5 == 0 else 118
        image[y-1:y+2, 90:tip] = 25
    obs = {'texts': [{'text': '13', 'box': [145, 22, 169, 38]},
                     {'text': '11', 'box': [145, 222, 169, 238]}]}
    ref = {'kind': 'ruler', 'axis': 'y', 'box': [60, 27, 110, 224], 'confirmedUnit': 'cm'}
    return image, obs, ref


@pytest.mark.parametrize('indices', [None, [1, 0]])
@pytest.mark.parametrize('unit', ['user', 'printed'])
def test_missing_or_reversed_indices_require_unique_connected_major_marks(indices, unit):
    image, obs, ref = strip()
    if indices:
        ref['labelTexts'] = indices
    if unit == 'printed':
        obs['texts'][0]['text'] += ' cm'
        del ref['confirmedUnit']
    result = check(image, obs, ref)
    assert result['ok'] and result['intervals'] == 20 and result['lengthMm'] == 20
    assert result['ticks'] == pytest.approx([30, 230], abs=1)


@pytest.mark.parametrize('fault', ['competing row', 'no unit', 'missing printed numbers', 'ambiguous ratios',
                                   'conflicting interior number', 'missing fine tick', 'disconnected major tips'])
def test_graduations_cannot_settle_missing_or_conflicting_physical_evidence(fault):
    image, obs, ref = strip()
    if fault == 'competing row':
        image[:, 25:80] = image[:, 90:145]
        ref['box'][0] = 20
    elif fault == 'no unit':
        del ref['confirmedUnit']
    elif fault == 'missing printed numbers':
        obs['texts'].clear()
        ref['lengthMm'] = 20
    elif fault == 'ambiguous ratios':
        # Both 13→11 and 12→11 are supported graduation sizes. A claimed length cannot break the tie.
        obs['texts'].append({**obs['texts'][0], 'text': '12'})
        ref['lengthMm'] = 20
    elif fault == 'conflicting interior number':
        obs['texts'].append({'text': '12.5', 'box': [145, 122, 169, 138]})
    elif fault == 'missing fine tick':
        image[69:72] = 220
    else:
        image[:, 119:122] = 220
    result = check(image, obs, ref)
    assert not result['ok']
    if fault == 'no unit':
        assert result['needsUnit']


@pytest.mark.parametrize('legend,mm', [('1 cm per major division', 20), ('0.5 mm/minor tick', 10)])
def test_sparse_interior_anchor_with_printed_pitch(legend, mm):
    image, obs, ref = strip()
    del ref['confirmedUnit']
    obs['texts'] = [{'text': '12', 'box': [145, 122, 169, 138]},
                    {'text': legend, 'box': [145, 152, 169, 213]}]
    result = check(image, obs, ref)
    assert result['ok'] and result['lengthMm'] == mm and result['intervals'] == 20
    assert result['ticks'] == pytest.approx([30, 230], abs=1)
    assert 'sparse-label' in result['basis'] and legend in result['basis']


@pytest.mark.parametrize('fault', ['bare unit', 'competing row', 'gap', 'missing major', 'unbound legend',
                                   'disagreeing legend', 'off-major anchor', 'wrong length'])
def test_sparse_anchor_does_not_resolve_ambiguity(fault):
    image, obs, ref = strip()
    legend = {'text': '1 cm per major division', 'box': [145, 152, 169, 213]}
    obs['texts'][1] = legend
    if fault == 'bare unit':
        legend['text'] = 'cm'
        ref['lengthMm'] = 20
    elif fault == 'competing row':
        image[:, 25:80] = image[:, 90:145]
        ref['box'][0] = 20
    elif fault == 'gap':
        image[69:72] = 220
    elif fault == 'missing major':
        image[129:132, 118:] = 220
    elif fault == 'unbound legend':
        legend['box'] = [30, 152, 54, 213]
    elif fault == 'disagreeing legend':
        obs['texts'].append({**legend, 'text': '5 mm per major division'})
    elif fault == 'off-major anchor':
        obs['texts'][0]['box'] = [145, 62, 169, 78]
    else:
        ref['lengthMm'] = 10
    assert not check(image, obs, ref)['ok']


def test_exact_literal_endpoints():
    image, obs, ref = strip()
    obs['texts'][0]['text'], obs['texts'][1]['text'] = '0 cm', '2'
    ref['labelTexts'] = ['2', '0 cm']
    result = check(image, obs, ref)
    assert result['ok'] and result['lengthMm'] == 20 and 'literal' in result['basis']
    ref['labelTexts'] = [0, '0 cm']
    assert not check(image, obs, ref)['ok']
    ref['labelTexts'] = ['2', '0 cm']
    obs['texts'].append(obs['texts'][0].copy())
    assert not check(image, obs, ref)['ok']
