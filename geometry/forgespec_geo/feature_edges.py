"""Refine an axis-aligned feature citation from opposed luminance steps in original pixels."""

from io import BytesIO

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks


def _edge(band, centre, radius, left):
    # Average along the edge before looking for gradients between adjacent pixels.
    start = max(0, centre - radius - 3)
    pixels = band[:, start:centre + radius + 4].mean(axis=0)
    gradient = np.diff(gaussian_filter1d(pixels, 1.0))
    strength = np.abs(gradient)
    peaks = [i for i in find_peaks(strength, height=4)[0] if abs(start + i + .5 - centre) <= radius]
    if not peaks:
        return None
    best = max(peaks, key=strength.__getitem__)
    for i in peaks:
        if abs(i - best) <= 2:
            continue
        # A competitive step is ambiguous. Even a weaker exterior step can
        # mean the strongest one was the edge of a label, not the silhouette.
        exterior = i < best if left else i > best
        if strength[i] >= (.35 if exterior else .75) * strength[best]:
            return None
    return start + best + .5, np.sign(gradient[best])


def _check(gray, feature):
    box = feature.get('box')
    axis = feature.get('axis')
    if axis not in ('x', 'y') or not isinstance(box, (tuple, list)) or len(box) != 4:
        return {'ok': False, 'reason': 'invalid feature axis or box'}
    if not all(isinstance(v, (int, float)) and np.isfinite(v) for v in box):
        return {'ok': False, 'reason': 'invalid feature box coordinates'}
    a, c, b, d = map(round, box)
    if axis == 'y':
        gray = gray.T
        a, c, b, d = c, a, d, b
    height, width = gray.shape
    if not (0 <= a < b <= width and 0 <= c < d <= height and b-a >= 12 and d-c >= 8):
        return {'ok': False, 'reason': 'feature box too small or outside the image'}

    span = b - a
    radius = max(4, round(.10 * span))
    # Avoid corners. Require the same pair in a majority of disjoint strips,
    # not just the highest-contrast label or shadow in a pooled profile.
    cuts = np.unique(np.linspace(c + .15 * (d-c), c + .85 * (d-c), 33).astype(int))
    required = .60 * (len(cuts) - 1)
    pairs = []
    for y0, y1 in zip(cuts, cuts[1:]):
        left = _edge(gray[y0:y1], a, radius, True)
        right = _edge(gray[y0:y1], b, radius, False)
        if left and right and left[1] == -right[1]:
            pairs.append((left[0], right[0], left[1]))
    for sign in (-1, 1):
        points = np.array([(a, b) for a, b, polarity in pairs if polarity == sign])
        if len(points) < required:
            continue
        centre = np.median(points, axis=0)
        coherent = points[np.max(np.abs(points - centre), axis=1) <= max(2, .025*span)]
        if len(coherent) >= required:
            return {'ok': True, 'ends': np.median(coherent, axis=0).tolist()}
    return {'ok': False, 'reason': 'no unique opposed silhouette edges supported across the feature box'}


def verify(image: bytes, obs: dict) -> list[dict | None]:
    """One result per feature; uncited axes are not measurements."""
    features = obs.get('features') or []
    if not any(f.get('axis') for f in features):
        return [None] * len(features)
    try:
        with Image.open(BytesIO(image)) as im:
            if im.size != (obs.get('width', im.width), obs.get('height', im.height)):
                reason = 'image size differs from the observation'
            else:
                gray = np.asarray(im.convert('L'))
                return [_check(gray, f) if f.get('axis') else None for f in features]
    except (OSError, Image.DecompressionBombError):
        reason = 'could not decode feature image'
    return [{'ok': False, 'reason': reason} if f.get('axis') else None for f in features]
