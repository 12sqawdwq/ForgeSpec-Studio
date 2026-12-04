"""Measure original-pixel spans. No physical scale is inferred from an object's appearance."""

from __future__ import annotations

import math

from . import library, standards as S
from .spec import Measurement, SurveySample


def _span(box, axis, obs):
    if axis not in ("x", "y") or not isinstance(box, (tuple, list)) or len(box) != 4:
        return 0
    if not all(type(v) in (int, float) and math.isfinite(v) for v in box):
        return 0
    x, y, right, bottom = box
    if not (0 <= x <= right <= obs['width'] and 0 <= y <= bottom <= obs['height']):
        return 0
    return right - x if axis == 'x' else bottom - y


def _reference(ref):
    if ref.get('kind') == 'standard_part':
        std = S.resolve_standard(ref.get('standard') or '')
        size, _ = S.parse_designation(ref.get('designation') or '')
        field = ref.get('field')
        if std and field in S.PARAM_LABELS:
            row = S.size_entry(std, size) or {}
            return row.get(field), f'{std} {size} {field}'
    elif ref.get('kind') in ('stated_dimension', 'ruler', 'coin'):
        return ref.get('lengthMm'), f"{ref['kind']}: {ref.get('description', '')}"
    return None, ''


def _target_span(obs, evidence):
    axis = evidence['axis']
    matches = [f for f in obs.get('features', []) if f.get('axis') == axis
               and _span(f.get('box'), axis, obs) > 1 and list(f['box']) == list(evidence['box'])]
    if len(matches) != 1:
        return None, 'no unique observed feature with this box and axis'
    check = matches[0].get('edgeCheck')
    if not isinstance(check, dict) or check.get('ok') is not True:
        return None, check.get('reason') if isinstance(check, dict) and check.get('reason') else 'target edges not checked'
    ends = check.get('ends')
    if (not isinstance(ends, (tuple, list)) or len(ends) != 2
            or not all(type(v) in (int, float) and math.isfinite(v) for v in ends)
            or not 0 <= ends[0] < ends[1] <= obs['width' if axis == 'x' else 'height']
            or ends[1] - ends[0] <= 1):
        return None, 'invalid checked edge endpoints'
    return ends[1] - ends[0], None


def _plane_source(obs, ref, evidence):
    target = list(evidence['box'])

    def matches(box):
        return (isinstance(box, (tuple, list)) and all(type(v) in (int, float) for v in box)
                and list(box) == target)

    axes = {f['axis'] for f in obs.get('features', []) if matches(f.get('box')) and f.get('axis') in ('x', 'y')}
    if axes != {evidence['axis']} or any(matches(t.get('box')) for t in obs.get('texts', []) + obs['scaleRefs']):
        return None
    for key, source in [('userPlaneFeatureBoxes', 'user'), ('sameSurfaceFeatureBoxes', 'vision')]:
        boxes = ref.get(key)
        if source == 'vision' and (obs.get('view') or {}).get('value') != 'top':
            continue
        if isinstance(boxes, list) and any(matches(box) for box in boxes):
            return source
    return None


def measure(evidence, observations, previous):
    samples, rejected = [], []
    for e in evidence:
        obs = observations.get(e.get('imageId'))
        if not obs:
            if previous:
                for s in previous.samples:
                    if (s.imageId == e.get('imageId') and s.axis == e.get('axis') and
                            list(s.box) == list(e.get('box') or []) and s not in samples):
                        samples.append(s)
                rejected += previous.rejected
            continue
        raw = _span(e.get('box'), e.get('axis'), obs)
        if raw <= 1:
            continue
        photo = obs.get('kind') == 'photo'
        for ref in obs.get('scaleRefs', []):
            plane = None
            px = raw
            refined = None
            if photo and ref.get('kind') == 'ruler':
                # A photographed ruler scales only through its pixel check; the model's length is never used.
                verified = ref.get('check') or {}
                if verified.get('ok') is not True:
                    rejected.append(f"ruler '{ref.get('description', '')}': {verified.get('reason', 'not checked against the image')}")
                    continue
                ta, tb = verified['ticks']
                span, mm, basis = tb - ta, verified['lengthMm'], f"ruler: {verified['basis']}"
                if span <= 1:
                    continue
                refined, reason = _target_span(obs, e)
                if refined is None:
                    rejected.append(f'target edges: {reason}')
                    continue
                px = refined
                plane = _plane_source(obs, ref, e)
            else:
                span = _span(ref.get('box'), ref.get('axis'), obs)
                if span <= 1:
                    continue
                mm, basis = _reference(ref)
            if type(mm) not in (int, float) or not math.isfinite(mm) or mm <= 0:
                continue
            value = mm * px / span
            # Each endpoint rounded to a pixel: both spans can err by one pixel in opposite directions.
            error = mm * (px + 1) / (span - 1) - value
            ortho = obs.get('kind') in ('drawing', 'cad_screenshot') and obs.get('view', {}).get('value') in ('top', 'front', 'side')
            low = plane is None and not ortho and (photo or ref.get('planar') is not True)
            sample = SurveySample(imageId=e['imageId'], box=e['box'], axis=e['axis'], scaleRef=basis,
                                  scaleBox=ref['box'], scaleAxis=ref['axis'], lengthMm=mm, valueMm=value,
                                  uncertaintyMm=error, lowConfidence=low, planeSource=plane,
                                  rawSpanPx=raw if refined is not None else None, refinedSpanPx=refined)
            if sample not in samples:
                samples.append(sample)
    return Measurement(samples=samples, rejected=sorted(set(rejected))) if samples or rejected else None


def designations(name, value):
    if name == 'clearance_diameter_mm':
        return [size for size, row in S.table()['rules']['iso273_clearance']['table'].items() if row['medium'] == value]
    return [r['designation'] for r in library.rows('GB/T 1243') if r.get('status') != 'unverified' and r['p'] == value]


def resolve(measurement, name, family):
    """Common interval; independent views are not assumed to cancel systematic scale error."""
    samples = measurement.samples
    lo = max(s.valueMm - s.uncertaintyMm for s in samples)
    hi = min(s.valueMm + s.uncertaintyMm for s in samples)
    if lo > hi:
        measurement.uncertaintyMm = None
        return None, None, 'survey.conflict'
    value = (hi + lo) / 2
    error = (hi - lo) / 2
    measurement.uncertaintyMm = error
    if any(s.lowConfidence for s in samples):
        # No plane basis (a photo whose scale is not known to lie in the measured plane): the samples stay as
        # options to confirm, but no millimetre value is written as measured.
        return None, None, 'survey.uncertain'
    if error > max(0.5, 0.05 * value):
        return value, None, 'survey.uncertain'
    if any(s.planeSource for s in samples):
        return value, None, None
    if name == 'module_mm':
        candidates = [r['module'] for r in library.rows('GB/T 1357') if r['series'] == 'I' and r.get('status') != 'unverified']
        basis = 'GB/T 1357 series I'
    elif name == 'clearance_diameter_mm':
        candidates = [r['medium'] for r in S.table()['rules']['iso273_clearance']['table'].values()]
        basis = 'ISO 273 medium'
    elif name == 'pitch_mm' and family in ('sprocket', 'roller_chain'):
        candidates = [r['p'] for r in library.rows('GB/T 1243') if r.get('status') != 'unverified']
        basis = 'GB/T 1243 chain pitch'
    elif name in ('length_mm', 'thickness_mm', 'height_mm', 'width_mm', 'diameter_mm'):
        decade = 10 ** math.floor(math.log10(value))
        candidates = [decade * n for n in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)]
        basis = 'preferred engineering number'
    else:
        return value, None, None
    fits = {c for c in candidates if lo <= c <= hi}
    if len(fits) != 1:
        return value, None, None
    snapped = fits.pop()
    measurement.uncertaintyMm = max(hi - snapped, snapped - lo)
    return snapped, f'{basis}: {value:g} -> {snapped:g} mm', None
