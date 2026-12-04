from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from forgespec_geo.feature_edges import verify


def test_checker_card_original_pixel_boundaries():
    path = Path(__file__).parents[2] / 'harness/eval/images/checker-card.jpg'
    # Hand-inspected scanlines on the 1222x808 JPEG, not scaled from an SD spec:
    # y=285: left 675/676, right 909/910; y=395: 670/671, 909/910;
    # y=455: 668/669, 909/910. The left body edge visibly slopes.
    feature = {'axis': 'x', 'box': [660, 236, 916, 492]}
    result, = verify(path.read_bytes(), {'width': 1222, 'height': 808, 'features': [feature]})
    assert result['ok']
    left, right = result['ends']
    assert 668 <= left <= 676
    assert 908 <= right <= 911


def check_pixels(im, feature):
    buf = BytesIO()
    Image.fromarray(im).save(buf, format='PNG')
    return verify(buf.getvalue(), {'features': [feature]})[0]


@pytest.mark.parametrize('axis', ['x', 'y'])
@pytest.mark.parametrize('invert', [False, True])
def test_shadow_and_interior_mark_do_not_displace_supported_edges(axis, invert):
    im = np.full((90, 220), 240, dtype=np.uint8)
    im[10:80, 45:171] = 213   # weaker outer shadow step
    im[10:80, 50:165] = 40
    im[29:43, 56:159] = 255   # brighter than either edge, but only on some rows
    if invert:
        im = 255 - im
    box = [47, 10, 169, 80]
    if axis == 'y':
        im, box = im.T, [10, 47, 80, 169]
    assert check_pixels(im, {'axis': axis, 'box': box}) == {'ok': True, 'ends': [49.5, 164.5]}


@pytest.mark.parametrize('scene', ['blank', 'duplicate', 'internal', 'one side', 'same sign', 'sparse'])
def test_unconfirmed_edge_pair_is_not_a_measurement(scene):
    im = np.full((80, 220), 255, dtype=np.uint8)
    if scene == 'duplicate':
        im[:, 50:165] = 100
        im[:, 55:60] = 255
    elif scene == 'internal':
        im[:, 50:165] = 180
        im[:, 56:159] = 20  # stronger label than body edge
    elif scene == 'one side':
        im[:, 50:] = 100
    elif scene == 'same sign':
        im[:, 50:] = 160
        im[:, 165:] = 40
    elif scene == 'sparse':
        im[32:45, 50:165] = 20
    result = check_pixels(im, {'axis': 'x', 'box': [50, 5, 165, 75]})
    assert not result['ok'] and result['reason'] and 'ends' not in result


def test_invalid_pixels_leave_results_aligned():
    features = [{}, {'axis': 'x', 'box': [1, 2, 24, 12]}, {}]
    before, failure, after = verify(b'corrupt', {'features': features})
    assert before is after is None
    assert not failure['ok'] and failure['reason']
    buf = BytesIO()
    Image.new('L', (32, 16)).save(buf, format='PNG')
    before, failure, after = verify(buf.getvalue(), {'width': 320, 'height': 160, 'features': features})
    assert before is after is None
    assert not failure['ok'] and 'size' in failure['reason']
