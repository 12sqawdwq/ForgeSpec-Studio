"""Verify a photographed ruler span from the original pixels before it may scale anything.

Covers straight, axis-aligned graduated rules (rulers, a caliper's main scale) with dark or light graduation lines,
mm or half-mm graduations, a printed value at each end of the span and a printed or user-confirmed mm or cm unit.
A single numbered major mark requires a same-row legend stating the pitch per major or minor division. Block scale bars
without printed values, inch scales, tilted or curved rules and vernier readings are not covered and stay unverified.

The vision model only proposes the span box, its axis and which two texts are the printed values; the length comes
from those printed values and the unit, and the pixels must show tick lines at both ends with every
graduation in between. Equal spacing alone never fixes a unit. A model's planar claim is not checked here and is
not evidence: a photographed scale is never assumed to lie in the measured plane.
"""

from __future__ import annotations

import re
from io import BytesIO

import numpy as np
from PIL import Image
from scipy.ndimage import find_objects, label, median_filter, uniform_filter1d

TOKEN = re.compile(r'(\d+(?:\.\d+)?)?\s*(mm|cm|inches|inch|in|"|″)?', re.I)
PITCH_LEGEND = re.compile(r'(\d+(?:\.\d+)?)\s*(mm|cm|inch(?:es)?|in|"|″)\s*(?:/|per)\s*'
                          r'(?:(major|minor)\s+)?(?:division|div|tick)', re.I)
GRADUATIONS_MM = (0.5, 1.0)


def _profile(gray: np.ndarray, box, axis: str, margin: int) -> tuple[np.ndarray, int]:
    x0, y0, x1, y1 = (int(v) for v in box)
    if axis == "x":
        lo, hi = max(0, x0 - margin), min(gray.shape[1], x1 + margin + 1)
        return gray[y0:y1 + 1, lo:hi].mean(axis=0), lo
    lo, hi = max(0, y0 - margin), min(gray.shape[0], y1 + margin + 1)
    return gray[lo:hi, x0:x1 + 1].mean(axis=1), lo


def _smooth(p: np.ndarray, w: int) -> np.ndarray:
    w = max(3, w | 1)
    pad = np.pad(p, w // 2, mode="edge")
    return np.convolve(pad, np.ones(w) / w, mode="valid")


def _pitch(d: np.ndarray) -> float | None:
    """Fundamental tick period from the autocorrelation of the detrended profile."""
    x = d - d.mean()
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]
    for lag in range(3, len(ac) // 3):
        if ac[lag] > 0.3 and ac[lag] >= ac[lag - 1] and ac[lag] >= ac[lag + 1]:
            return float(lag)
    return None


def _ticks(p: np.ndarray, pitch: float, dark: bool) -> tuple[np.ndarray, float]:
    """Line centres of one polarity and their mean peak height: thin lines peak higher than the gaps between them."""
    d = p - _smooth(p, int(3 * pitch))
    s = -d if dark else d
    thr = 0.5 * np.std(s)
    peaks = [i for i in range(1, len(s) - 1) if s[i] > thr and s[i] >= s[i - 1] and s[i] > s[i + 1]]
    kept: list[int] = []
    for i in peaks:  # one line per half pitch: keep the stronger extremum
        if kept and i - kept[-1] < 0.5 * pitch:
            if s[i] > s[kept[-1]]:
                kept[-1] = i
            continue
        kept.append(i)
    out = []
    for i in kept:  # sub-pixel centre from the parabola through the extremum
        a, b, c = s[i - 1], s[i], s[i + 1]
        den = a - 2 * b + c
        out.append(i + (0.5 * (a - c) / den if den else 0.0))
    return np.array(out), float(np.mean(s[kept])) if kept else 0.0


def _regular(ticks: np.ndarray) -> float | None:
    if len(ticks) < 3:
        return None
    gaps = np.diff(ticks)
    pitch = float(np.median(gaps))
    return pitch if np.all(np.abs(gaps - pitch) <= 0.25 * pitch) else None


def _checker_bar(gray, obs, ref):
    """Two complementary rows with a printed total at the right end; never infer cm from block count."""
    if ref.get("axis") != "x" or not ref.get("box"):
        return None
    x, y, r, b = ref["box"]
    w, h = r - x, b - y
    if h < 12 or w < 5 * h:
        return None
    left, right = max(0, x - w // 10), min(gray.shape[1], r + w // 10)
    strip = gray[y:b, left:right]
    top = np.median(strip[h // 5:2 * h // 5], axis=0)
    bottom = np.median(strip[3 * h // 5:4 * h // 5], axis=0)
    contrast = median_filter(top - bottom, size=max(3, (w // 80) | 1))
    signs = np.where(contrast > 40, 1, np.where(contrast < -40, -1, 0))
    edges = np.r_[0, np.flatnonzero(np.diff(signs)) + 1, len(signs)]
    cells = [(a + left, z + left, signs[a]) for a, z in zip(edges, edges[1:]) if signs[a] and z - a >= w / 40]
    if len(cells) < 4:
        return None
    pitch = float(np.median([z - a for a, z, _ in cells]))
    if (any(abs(z - a - pitch) > 0.15 * pitch for a, z, _ in cells)
            or any(q - z > 0.08 * pitch or sign == other for (_, z, sign), (q, _, other) in zip(cells, cells[1:]))
            or abs(cells[0][0] - x) > 0.35 * pitch or abs(cells[-1][1] - r) > 0.35 * pitch):
        return None
    a, z = cells[0][0], cells[-1][1]
    pad = max(2, int(0.15 * pitch))
    if a - left < pad or right - z < pad or signs[a-left-pad:a-left].any() or signs[z-left:z-left+pad].any():
        return None  # A clipped sequence is not the total span, even if its last cell carries the legend.
    legend = sorted((t for t in obs.get("texts", []) if a < (t['box'][0] + t['box'][2]) / 2 < z
                     and z - 1.1 * pitch < (t['box'][0] + t['box'][2]) / 2
                     and y < (t['box'][1] + t['box'][3]) / 2 < b), key=lambda t: t['box'][0])
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(cm|mm)", ' '.join(t['text'].strip() for t in legend), re.I)
    if not match:
        return None
    mm = float(match[1]) * (10 if match[2].lower() == 'cm' else 1)
    # Only support bars numbered in whole units, one cell per printed unit. Do not infer a
    # different subdivision to reconcile a misread numeral with the observed cell count.
    if float(match[1]) != len(cells) or (ref.get('lengthMm') is not None and ref['lengthMm'] != mm):
        return None
    return {'ok': True, 'lengthMm': mm, 'ticks': [int(a), int(z)], 'intervals': len(cells), 'graduationMm': mm / len(cells),
            'basis': f'{len(cells)} complementary checker cells verified in pixels; terminal total {match[0]} from observation, not independent OCR'}


def _local_row(gray, box, axis, annotations):
    """Find a complete fine train connected to longer marks at the label-facing edge.

    Neither the printed values nor the proposed length participate in choosing marks.
    A broad box around both edges of a ruler has no unique label-facing edge.
    """
    along = 0 if axis == 'x' else 1
    cross = 1 - along
    a, b = box[along], box[along + 2]
    left, right = box[cross], box[cross + 2]
    width = right - left
    if width < 16 or b <= a:
        return None
    if all(t[cross + 2] <= left for t in annotations):
        reverse = False
    elif all(t[cross] >= right for t in annotations):
        reverse = True
    else:
        return None
    margin = max(6, int(0.04 * (b - a)))
    start = max(0, a - margin)
    image = gray.T if axis == 'x' else gray
    pixels = image[start:b + margin + 1, left:right + 1]
    if reverse:
        pixels = pixels[:, ::-1]
    step = max(2, width // 16)
    profiles = [pixels[:, x:x + step].mean(axis=1) for x in range(0, width - step + 1, step)]
    candidates = []
    for j, profile in enumerate(profiles):
        est = _pitch(profile - _smooth(profile, max(9, (b - a) // 4)))
        if not est or width < 4 * est:
            continue  # A narrow, explicitly selected tick row must pass the original end checks.
        dark = _ticks(profile, est, True)[1] >= _ticks(profile, est, False)[1]
        found = _ticks(profile, est, dark)[0] + start
        ticks = found[(found >= a - est / 2) & (found <= b + est / 2)]
        pitch = _regular(ticks)
        if not pitch:
            continue
        candidates.append((j, ticks, pitch, dark))
    if not candidates:
        return None
    # Adjacent slices through one set of lines must agree; do not rank competing grids.
    j, ticks, pitch, dark = candidates[len(candidates) // 2]
    if abs(ticks[0] - a) > .3 * pitch or abs(ticks[-1] - b) > .3 * pitch:
        return None
    if any(len(t) != len(ticks) or np.max(abs(t - ticks)) > .25 * pitch or d != dark
           for _, t, _, d in candidates):
        return None
    # Each major line must reach continuously from the fine train to the label-facing edge.
    radius = max(1, int(.2 * pitch))
    strengths = []
    for profile in profiles[:candidates[-1][0] + 1]:
        contrast = profile - _smooth(profile, int(pitch))
        if dark:
            contrast = -contrast
        strengths.append([np.max(contrast[max(0, round(t-start)-radius):round(t-start)+radius+1]) for t in ticks])
    if np.min(strengths[candidates[0][0]:]) < 18:
        return None  # A gap between parallel trains, not slices of the same lines.
    # A slanted rule can put a major line tip just inside the proposed edge.
    # Pool about half a graduation at that edge, not the entire width of the rule.
    tip = min(j + 1, max(1, int(np.ceil(.5 * pitch / step))))
    strength = np.min([np.mean(strengths[:tip], axis=0), *strengths[tip:j + 1]], axis=0)
    strong = strength > max(18, .5 * strength.max())
    major = np.flatnonzero(strong)
    if len(major) < 3 or min(np.diff(major)) < 2 or np.ptp(np.diff(major)) != 0:
        return None
    if strength[~strong].max() > .67 * strength[strong].min():
        return None  # No clear contrast separation between the long and short marks.
    ends = []
    for t in annotations:
        hits = [i for i in major if t[along] - .3*pitch <= ticks[i] <= t[along + 2] + .3*pitch]
        if len(hits) != 1:
            return None
        ends.append(hits[0])
    if ends[1] <= ends[0] or max(abs(ticks[ends[0]] - a), abs(ticks[ends[1]] - b)) > 2 * pitch:
        return None
    local = list(box)
    first, last = candidates[0][0] * step, (candidates[-1][0] + 1) * step - 1
    local[cross], local[cross + 2] = (right - last, right - first) if reverse else (left + first, left + last)
    local[along], local[along + 2] = (round(ticks[i]) for i in ends)
    return local


def _partial_row(gray, box, axis, annotations, *, sparse=False):
    """A box can contain the roots of the ticks but stop short of their numbered tips.

    Follow connected ink toward the numbers. The common band of ink at the roots
    gives the fine profile; only the longest, regularly recurring lines can be ends.
    """
    along = int(axis == 'y')
    cross = 1 - along
    a, b = box[along], box[along + 2]
    left, right = box[cross], box[cross + 2]
    if all(t[cross] > right for t in annotations):
        boundary = min(t[cross] for t in annotations)
        lo, hi, positive = left, boundary, True
    elif all(t[cross + 2] < left for t in annotations):
        boundary = max(t[cross + 2] for t in annotations)
        lo, hi, positive = boundary, right, False
    else:
        return None
    rough, _ = _profile(gray, box, axis, max(6, (b - a) // 25))
    pitch = _pitch(rough - _smooth(rough, max(9, (b - a) // 4)))
    gap = boundary - right if positive else left - boundary
    if not pitch or right - left < 3 * pitch or not (0 if sparse else pitch) <= gap <= 6 * pitch:
        return None
    start = max(0, a - int(2 * pitch))
    pixels = (gray if along else gray.T)[start:b + int(2 * pitch) + 1, lo:hi + 1]
    dark = _ticks(rough, pitch, True)[1] >= _ticks(rough, pitch, False)[1]
    contrast = pixels - uniform_filter1d(pixels, max(3, int(pitch) | 1), axis=0)
    blobs, _ = label((-contrast if dark else contrast) > 20)
    marks = []
    for y, x in find_objects(blobs):
        centre = start + (y.start + y.stop - 1) / 2
        if a - pitch <= centre <= b + pitch and x.stop - x.start >= pitch and y.stop - y.start <= .5 * pitch:
            marks.append((centre, lo + x.start, lo + x.stop - 1))
    if not marks:
        return None
    ticks, roots, tips = np.array(sorted(marks)).T
    fine = _regular(ticks)
    if not fine or abs(fine - pitch) > .25 * pitch:
        return None  # Includes disconnected or competing lines at the same station.
    common_lo, common_hi = max(roots), min(tips)
    if min(common_hi, right) - max(common_lo, left) < .5 * fine:
        return None
    lengths = tips - roots
    majors = np.flatnonzero(lengths >= max(lengths) - .5 * fine)
    if (len(majors) < 3 or min(np.diff(majors)) < 2 or np.ptp(np.diff(majors)) != 0
            or min(lengths[majors]) - max(np.delete(lengths, majors)) < .75 * fine):
        return None
    # A line extended at the opposite edge is not a major mark on the numbered side.
    facing = tips if positive else -roots
    for i in majors:
        neighbors = [j for j in (i - 1, i + 1) if 0 <= j < len(ticks)]
        if facing[i] - max(facing[neighbors]) < .75 * fine:
            return None
    if sparse:
        # The label need not be an endpoint. Both span ends must still be major ticks.
        t, = annotations
        hits = [i for i in majors if t[along] - .3*fine <= ticks[i] <= t[along + 2] + .3*fine]
        if len(hits) != 1 or (t[cross] - tips[hits[0]] if positive else roots[hits[0]] - t[cross + 2]) > fine:
            return None
        first, last = majors[0], majors[-1]
        if max(abs(ticks[first] - a), abs(ticks[last] - b)) > fine or t[cross + 2] - t[cross] > 4 * fine:
            return None
        if np.max(abs(ticks[first:last+1] - np.linspace(ticks[first], ticks[last], last-first+1))) > .3 * fine:
            return None
        return [float(ticks[first]), float(ticks[last])], int(last - first), int(majors[1] - first)
    ends = []
    for t, end in zip(annotations, (a, b)):
        hits = [i for i in majors if t[along] - .3*fine <= ticks[i] <= t[along + 2] + .3*fine]
        if len(hits) != 1 or abs(ticks[hits[0]] - end) > fine:
            return None
        i = hits[0]
        tip_gap = t[cross] - tips[i] if positive else roots[i] - t[cross + 2]
        if tip_gap > fine:
            return None
        ends.append(i)
    local = list(box)
    local[cross], local[cross + 2] = int(common_lo), int(common_hi)
    local[along], local[along + 2] = (round(ticks[i]) for i in ends)
    return local


def check(gray: np.ndarray, obs: dict, ref: dict) -> dict:
    texts = obs.get("texts") or []
    tokens = [TOKEN.fullmatch(t["text"].strip().lower()) for t in texts]
    printed_units = {m[2] for m in tokens if m and m[2]}
    confirmed = ref.get("confirmedUnit") if not printed_units else None

    def fail(reason):
        result = {"ok": False, "reason": reason}
        if not printed_units and confirmed not in ("mm", "cm"):
            result["needsUnit"] = True
        return result

    box, axis = ref.get("box"), ref.get("axis")
    if not box or axis not in ("x", "y"):
        return fail("no tick-to-tick span box with an axis")
    checker = _checker_bar(gray, obs, ref)
    if checker:
        return checker
    a, b = (box[0], box[2]) if axis == "x" else (box[1], box[3])
    labels = ref.get("labelTexts")
    along = int(axis == 'y')
    inferred = labels is None
    literal = False
    if isinstance(labels, list):
        indices = []
        for v in labels:
            if isinstance(v, str) and re.fullmatch(r'\d+(?:\.\d+)?(?:\s*(?:mm|cm))?', v, re.I):
                hits = [i for i, t in enumerate(texts) if t['text'] == v]
                if len(hits) != 1:
                    return fail('literal endpoint does not uniquely match a printed value')
                v, literal = hits[0], True
            indices.append(v)
        labels = indices
    if inferred:
        numbers = [i for i, token in enumerate(tokens) if token and token[1]]
        if len(numbers) == 1:
            # Require a transcribed pitch legend, not a guessed length or a bare unit.
            anchor = texts[numbers[0]]['box']
            cross = 1 - along
            legends = [(t['box'], m) for t in texts if (m := PITCH_LEGEND.fullmatch(t['text'].strip()))]
            if len(legends) != 1:
                return fail('one printed anchor cannot establish the physical graduation pitch')
            pos, m = legends[0]
            if (min(anchor[cross+2], pos[cross+2]) <= max(anchor[cross], pos[cross])
                    or not a <= (pos[along] + pos[along+2]) / 2 <= b
                    or printed_units - {'mm', 'cm'} or m[2].lower() not in ('mm', 'cm') or not m[3]):
                return fail('no unique metric pitch legend beside the anchor')
            if len(printed_units) > 1 or (confirmed is not None and confirmed not in ('mm', 'cm')):
                return fail('ambiguous anchor unit')
            row = _partial_row(gray, box, axis, [anchor], sparse=True)
            if not row:
                return fail('no unique continuous major row with the printed anchor')
            ends, count, stride = row
            if pos[cross+2] - pos[cross] > 4 * (ends[1] - ends[0]) / count:
                return fail('pitch legend has ambiguous row membership')
            graduation = float(m[1]) * (10 if m[2].lower() == 'cm' else 1)
            if m[3].lower() == 'major':
                graduation /= stride
            length = count * graduation
            if graduation not in GRADUATIONS_MM or ref.get('lengthMm', length) != length:
                return fail('stated pitch or span conflicts with the graduation count')
            return {'ok': True, 'ticks': ends, 'intervals': count, 'lengthMm': length, 'graduationMm': graduation,
                    'basis': f'sparse-label recovery: anchor {texts[numbers[0]]["text"]}, printed {m[0]} '
                             f'(observation, not independent OCR); {count} intervals on one connected major row'}
        # Only resolve missing indices when the pixels independently identify the major marks below.
        labels = []
        for end in (a, b):
            hits = [i for i, (t, token) in enumerate(zip(texts, tokens)) if token and token[1]
                    and t['box'][along] - .04*(b-a) <= end <= t['box'][along + 2] + .04*(b-a)]
            if len(hits) != 1:
                return fail("the span does not cite the printed values at both ends and has no unique endpoint pair")
            labels.append(hits[0])
    if not (isinstance(labels, list) and len(labels) == 2 and all(type(i) is int and 0 <= i < len(texts) for i in labels)):
        return fail("the span does not cite the printed values at both ends")
    values = [tokens[i][1] if tokens[i] else None for i in labels]
    if not all(values) or float(values[0]) == float(values[1]):
        return fail(f"printed values {[texts[i]['text'] for i in labels]} are not two different numbers")
    if not printed_units.intersection(("mm", "cm")) and confirmed not in ("mm", "cm"):
        return fail("no printed mm or cm unit")

    ordered = sorted(labels, key=lambda i: texts[i]['box'][along])
    annotations = [texts[i]['box'] for i in ordered]
    localized = _local_row(gray, box, axis, annotations)
    partial = None if localized else _partial_row(gray, box, axis, annotations)
    localized = localized or partial
    if inferred and not localized:
        return fail("no unique major graduation row for the uncited endpoint values")
    original = box
    if localized:
        labels = ordered
        values = [tokens[i][1] for i in labels]
        box = localized
        along = 0 if axis == 'x' else 1
        a, b = box[along], box[along + 2]
    rough, offset = _profile(gray, box, axis, margin=max(6, int(0.04 * (b - a))))
    est = _pitch(rough - _smooth(rough, max(9, int((b - a) / 4))))
    if not est:
        return fail("no periodic graduation lines along the span")
    dark = _ticks(rough, est, True)[1] >= _ticks(rough, est, False)[1]
    found, _ = _ticks(rough, est, dark)
    found = found + offset
    ticks = found[(found >= a - 0.5 * est) & (found <= b + 0.5 * est)]
    pitch = _regular(ticks)
    if not pitch:
        return fail("graduation lines are irregular, occluded or missing along the span")
    cross = 1 if axis == 'x' else 0
    if not localized and box[cross + 2] - box[cross] >= 4 * pitch:
        return fail("no unique graduation row and label-facing endpoint marks in the broad span box")
    tol = max(2.0, 0.3 * pitch)
    ta, tb = ticks[np.argmin(np.abs(ticks - a))], ticks[np.argmin(np.abs(ticks - b))]
    if abs(ta - a) > tol or abs(tb - b) > tol:
        return fail(f"span ends {a}/{b} px are not on graduation lines (nearest {ta:.1f}/{tb:.1f}, pitch {pitch:.2f} px)")
    intervals = int(round((tb - ta) / pitch))
    if intervals < 2 or len(ticks[(ticks >= ta - 1) & (ticks <= tb + 1)]) != intervals + 1:
        return fail("graduation count between the span ends does not match the spacing")

    for end, i in zip((ta, tb), labels):
        t = texts[i]["box"]
        centre = (t[0] + t[2]) / 2 if axis == "x" else (t[1] + t[3]) / 2
        if not localized and abs(centre - end) > 2 * pitch:
            return fail(f"printed value '{texts[i]['text']}' is {abs(centre - end):.0f} px from its span end, beyond two graduations")
    along = 0 if axis == "x" else 1
    cross = 1 - along
    rows = [(texts[i]["box"][cross], texts[i]["box"][cross + 2]) for i in labels]
    lo, hi = max(r[0] for r in rows), min(r[1] for r in rows)
    if (hi <= lo or any(stop - start > (4 if localized else 3) * pitch for start, stop in rows)
            or (not partial and max(original[cross] - hi, lo - original[cross + 2]) > (3 if localized else 2) * pitch)):
        return fail("endpoint annotations do not share a row beside the selected graduations")

    units = set()
    for i, text in enumerate(texts):
        t = text["box"]
        if t[cross] >= hi or t[cross + 2] <= lo:
            continue
        token = tokens[i]
        if not token:
            continue
        number, word = token.groups()
        pos = (t[along] + t[along + 2]) / 2
        overlaps_end = localized and any(t[along] - .3*pitch <= end <= t[along + 2] + .3*pitch for end in (ta, tb))
        if i not in labels and number and (min(abs(pos - ta), abs(pos - tb)) <= 2 * pitch or overlaps_end):
            return fail("ambiguous endpoint annotations on the selected row")
        if localized and i not in labels and number and ta < pos < tb:
            predicted = ta + (tb-ta) * (float(number)-float(values[0])) / (float(values[1])-float(values[0]))
            if not t[along] - .3*pitch <= predicted <= t[along + 2] + .3*pitch:
                return fail("printed values on the major row imply conflicting scales")
        if not word:
            continue
        if t[cross + 2] - t[cross] > (4 if localized and i in labels else 3) * pitch:
            return fail("unit annotation has ambiguous row membership")
        # A legend beyond the cited span must still have the same uninterrupted tick train beneath it.
        if pos < a or pos > b:
            ext = list(box)
            end = a if pos < a else b
            ext[along], ext[along + 2] = int(min(end, pos)), int(max(end, pos))
            p, offset = _profile(gray, ext, axis, margin=int(2 * pitch))
            lines = _ticks(p, pitch, dark)[0] + offset
            lines = lines[(lines >= min(end, pos) - pitch / 2) & (lines <= max(end, pos) + pitch / 2)]
            if (not len(lines) or max(min(abs(lines - pos)), min(abs(lines - end))) > pitch / 2
                    or np.any(abs(np.diff(lines) - pitch) > pitch / 4)):
                continue
        units.add(word)
    if confirmed is not None:
        unit = confirmed
    elif len(units) == 1 and units <= {"mm", "cm"}:
        unit = units.pop()
    else:
        return fail("no unambiguous metric unit annotation on the selected graduation row")
    length = abs(float(values[1]) - float(values[0])) * {"mm": 1, "cm": 10}[unit]
    if not any(abs(length / intervals - g) < 1e-6 for g in GRADUATIONS_MM):
        return fail("annotated value difference and unit disagree with the graduation count")
    claimed = ref.get("lengthMm")
    if claimed is not None and abs(claimed - length) > 1e-6 * length:
        return fail(f"claimed {claimed:g} mm disagrees with the printed {values[0]}→{values[1]} ({length:g} mm)")
    return {"ok": True, "lengthMm": length, "ticks": [round(float(ta), 2), round(float(tb), 2)], "intervals": intervals,
            **({"unitSource": "user"} if confirmed else {}), "graduationMm": length / intervals,
            "basis": f"same-row observation annotations {values[0]}→{values[1]} {unit}{' (user-confirmed unit)' if confirmed else ''} "
            f"(not independent OCR); {intervals} graduation intervals verified in pixels"
            + ("; unique label-facing major marks on a localized graduation row" if localized else "")
            + ("; recovered literal endpoints by exact transcription" if literal else "")}


def verify(image: bytes, obs: dict) -> list[dict | None]:
    """One result per scale reference: a check for each photographed ruler, None for the rest."""
    refs = obs.get("scaleRefs") or []
    if obs.get("kind") != "photo" or not any(r.get("kind") == "ruler" for r in refs):
        return [None] * len(refs)
    with Image.open(BytesIO(image)) as im:
        gray = np.asarray(im.convert("L"), dtype=float)
    if gray.shape != (obs.get("height"), obs.get("width")):
        return [{"ok": False, "reason": "image size differs from the observation"} if r.get("kind") == "ruler" else None for r in refs]
    return [check(gray, obs, r) if r.get("kind") == "ruler" else None for r in refs]
