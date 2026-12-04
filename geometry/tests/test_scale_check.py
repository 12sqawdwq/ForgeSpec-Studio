"""Pixel checks of photographed rulers, on public-domain photos in harness/eval/images.

The observations below are hand-annotated stand-ins for vision output (text boxes, the span box and which texts
are its printed values); no vision model ran. Expected millimetres appear only in the assertions."""

import copy
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from forgespec_geo.analysis import analyze
from forgespec_geo.scale_check import verify

IMAGES = Path(__file__).parents[2] / "harness" / "eval" / "images"
CALIPER = (IMAGES / "caliper.jpg").read_bytes()
RULER = (IMAGES / "ruler.png").read_bytes()

# Caliper main scale: cm values printed just left of each cm graduation, mm graduations, "cm" and "in" labels.
TEXTS = [
    {"text": "2", "box": [354, 278, 366, 293], "dimension": False},
    {"text": "7", "box": [751, 278, 761, 293], "dimension": False},
    {"text": "cm", "box": [1441, 272, 1468, 284], "dimension": False},
    {"text": "in", "box": [1456, 255, 1474, 268], "dimension": False},
    {"text": "4", "box": [512, 278, 524, 293], "dimension": False},
    {"text": "12", "box": [1160, 278, 1192, 293], "dimension": False},
    {"text": "15", "box": [1399, 278, 1430, 293], "dimension": False},
]


def caliper(box, labels=(0, 1), texts=TEXTS, **extra):
    ref = {"kind": "ruler", "description": "caliper main scale", "box": box, "axis": "x", "labelTexts": list(labels), **extra}
    return {"kind": "photo", "width": 1978, "height": 752, "view": {"value": "top"}, "texts": copy.deepcopy(texts), "scaleRefs": [ref]}


def checked(image, obs):
    obs["scaleRefs"][0]["check"] = verify(image, obs)[0]
    return obs["scaleRefs"][0]["check"]


def test_checker_scale_uses_visible_cells_and_terminal_print_not_claimed_length():
    image = (IMAGES / 'checker-card.jpg').read_bytes()
    # Half-size copy of the real upload and its observer boxes, not manually selected ticks.
    ref = {'kind': 'ruler', 'axis': 'x', 'box': [80, 521, 1106, 642]}
    label = {'text': '10 cm', 'box': [1008, 561, 1106, 594]}
    obs = {'kind': 'photo', 'width': 1222, 'height': 808, 'texts': [label], 'scaleRefs': [ref]}
    c = checked(image, obs)
    assert c['ok'] and c['intervals'] == 10 and c['lengthMm'] == 100
    ref['lengthMm'] = 50
    assert not checked(image, obs)['ok']
    del ref['lengthMm']
    ref['box'][0] += 410  # Only a suffix of the same checker bar.
    assert not checked(image, obs)['ok']
    ref['box'][0] -= 410
    label['box'] = [1008, 100, 1106, 133]
    assert not checked(image, obs)['ok']


@pytest.mark.parametrize("box,labels,mm", [([368, 296, 766, 308], (0, 1), 50), ([368, 296, 526, 308], (0, 4), 20),
                                           ([1172, 296, 1413, 308], (5, 6), 30)])
def test_printed_values_and_unit_fix_the_length_and_pixels_confirm_every_graduation(box, labels, mm):
    c = checked(CALIPER, caliper(box, labels))
    assert c["ok"] and c["lengthMm"] == mm and c["intervals"] == mm and c["graduationMm"] == 1
    assert abs(c["ticks"][0] - box[0]) < 2 and abs(c["ticks"][1] - box[2]) < 2


@pytest.mark.parametrize("obs,reason", [
    (caliper([368, 296, 766, 308], texts=[t for t in TEXTS if t["text"] != "cm"]), "no printed mm or cm unit"),
    (caliper([368, 296, 526, 308], (0, 4), lengthMm=30), "claimed 30 mm disagrees with the printed 2→4 (20 mm)"),
    (caliper([205, 296, 1660, 308], (), lengthMm=20), "does not cite the printed values"),
    (caliper([205, 296, 1660, 308], lengthMm=20), "not on graduation lines"),
    (caliper([368, 296, 770, 308]), "not on graduation lines"),
    (caliper([368, 296, 766, 308], (0, 2)), "not two different numbers"),
    (caliper([368, 296, 766, 308], (5, 1)), "beyond two graduations"),
])
def test_unverifiable_readings_are_refused_with_the_reason(obs, reason):
    c = checked(CALIPER, obs)
    assert not c["ok"] and reason in c["reason"]


def test_combined_endpoint_supplies_printed_unit():
    obs = caliper([368, 296, 766, 308], texts=TEXTS[:2], confirmedUnit="mm")
    obs["texts"][0]["text"], obs["texts"][1]["text"] = "0 CM", "5"
    c = checked(CALIPER, obs)
    assert c["ok"] and c["lengthMm"] == 50 and c.get("unitSource") != "user"


@pytest.mark.parametrize("unit,values", [("cm", ("2", "7")), ("mm", ("20", "70"))])
def test_user_unit_completes_only_a_pixel_verified_span(unit, values):
    obs = caliper([368, 296, 766, 308], texts=TEXTS[:2])
    obs["texts"][0]["text"], obs["texts"][1]["text"] = values
    assert checked(CALIPER, obs)["needsUnit"]
    obs["scaleRefs"][0]["confirmedUnit"] = unit
    c = checked(CALIPER, obs)
    assert c["ok"] and c["lengthMm"] == 50 and c["unitSource"] == "user"


@pytest.mark.parametrize("fault", ["end off tick", "different rows", "extra endpoint", "wrong count", "missing labels"])
def test_asking_for_a_unit_does_not_approve_a_bad_span(fault):
    obs = caliper([368, 296, 766, 308], texts=TEXTS[:2])
    ref = obs["scaleRefs"][0]
    if fault == "end off tick":
        ref["box"][2] = 770
    elif fault == "different rows":
        obs["texts"][1]["box"] = [751, 255, 761, 268]
    elif fault == "extra endpoint":
        obs["texts"].append(obs["texts"][1].copy())
    elif fault == "wrong count":
        obs["texts"][1]["text"] = "8"
    else:
        del ref["labelTexts"]
    assert checked(CALIPER, obs)["needsUnit"]
    ref["confirmedUnit"] = "cm"
    c = checked(CALIPER, obs)
    assert not c["ok"] and not c.get("needsUnit")


@pytest.mark.parametrize("text", ["in", "0 IN", "mm", "0 MM"])
def test_confirmation_cannot_override_an_off_row_printed_unit(text):
    obs = caliper([368, 296, 766, 308], texts=TEXTS[:2], confirmedUnit="cm")
    obs["texts"].append({"text": text, "box": [751, 255, 761, 268]})
    c = checked(CALIPER, obs)
    assert not c["ok"] and not c.get("needsUnit")


def test_occluded_graduations_are_refused():
    with Image.open(BytesIO(CALIPER)) as im:
        im = im.convert("RGB")
        ImageDraw.Draw(im).rectangle((500, 285, 560, 315), fill=(150, 150, 150))  # derived in memory, not committed
        out = BytesIO()
        im.save(out, "PNG")
    c = checked(out.getvalue(), caliper([368, 296, 766, 308]))
    assert not c["ok"] and "irregular, occluded or missing" in c["reason"]


@pytest.mark.parametrize('fault', [None, 'two major marks under label', 'parallel row', 'missing tick',
                                   'off tick', 'off row', 'no scale'])
def test_local_row_and_label_facing_major_marks(fault):
    im = Image.new('L', (480, 120), 225)
    draw = ImageDraw.Draw(im)
    for i in range(42):
        x = 30 + i * 10
        if not (fault == 'missing tick' and i == 14):
            draw.line((x, 40 if i % 10 == 0 else 70, x, 99), fill=25, width=3)
    draw.text((30, 25), '0 cm', fill=20)
    draw.text((426, 25), '4', fill=20)
    texts = [{'text': '0 cm', 'box': [28, 24, 80, 38]}, {'text': '4', 'box': [423, 24, 438, 38]}]
    ref = {'kind': 'ruler', 'axis': 'x', 'box': [30, 40, 440, 99], 'labelTexts': [0, 1]}
    if fault == 'two major marks under label':
        texts[0]['box'][2] = 138
    elif fault == 'parallel row':
        draw.rectangle((0, 80, 479, 87), fill=225)  # Same pitch and phase, but disconnected lines.
    elif fault == 'off tick':
        ref['box'][2] -= 5
    elif fault == 'off row':
        texts[1]['box'] = [423, 101, 438, 116]
    elif fault == 'no scale':
        im = Image.new('L', im.size, 225)
    buf = BytesIO()
    im.save(buf, 'PNG')
    c = checked(buf.getvalue(), {'kind': 'photo', 'width': 480, 'height': 120, 'texts': texts, 'scaleRefs': [ref]})
    if fault is None:
        assert c['ok'] and c['lengthMm'] == 40 and c['intervals'] == 40
        assert c['ticks'] == pytest.approx([30, 430], abs=1)
        assert 'localized graduation row' in c['basis']
    else:
        assert not c['ok']


def test_a_ruler_with_one_printed_value_cannot_scale():
    # ruler.png prints "1" at the 10 mm graduation and "MM"; the 0 end has no printed value.
    texts = [{"text": "1", "box": [478, 460, 518, 604], "dimension": False}, {"text": "MM", "box": [611, 527, 762, 604], "dimension": False}]
    obs = {"kind": "photo", "width": 804, "height": 730, "view": {"value": "side"}, "texts": texts,
           "scaleRefs": [{"kind": "ruler", "description": "steel rule", "box": [204, 203, 569, 368], "axis": "x", "labelTexts": [0, 1], "lengthMm": 10}]}
    c = checked(RULER, obs)
    assert not c["ok"] and "not two different numbers" in c["reason"]


def spacer(obs, target):
    design = {"parts": [{"id": "p", "name": "spacer", "kind": "custom", "family": "spacer", "params": [
        {"name": "outer_diameter_mm", "source": "missing", "evidence": [{"imageId": "v", "box": target, "axis": "x"}]}]}],
        "assembly": {"instances": [{"id": "i", "partId": "p"}]}}
    result = analyze(design, [{"id": "v", "observation": obs}])
    return result, next(p for p in result["design"]["parts"][0]["params"] if p["name"] == "outer_diameter_mm")


def test_verified_photo_scale_without_target_plane_is_offered_for_confirmation():
    obs = caliper([368, 296, 766, 308], planar=True)
    checked(CALIPER, obs)
    # Synthetic target evidence; these tests exercise scale and plane handling, not edge detection.
    obs['features'] = [{'box': [847, 296, 1253, 308], 'axis': 'x', 'edgeCheck': {'ok': True, 'ends': [847, 1253]}}]
    result, p = spacer(obs, [847, 296, 1253, 308])  # the printed 8→13 interval stands in for an object
    sample, = p["measurement"]["samples"]
    # Scorer truth: the printed 50 mm interval. It reads 51.04 mm: 8→13 spans 406.0 px against 397.7 px for 2→7,
    # a scale change along the photographed caliper that a single verified span cannot remove.
    assert abs(sample["valueMm"] - 50) <= 0.025 * 50
    assert sample["lowConfidence"] and p["source"] == "missing" and p.get("value") is None
    gap = next(g for g in result["gaps"] if g["required"] and g["param"] == "outer_diameter_mm")
    assert gap["ruleId"] == "survey.uncertain"


@pytest.mark.parametrize('field,view,source', [('sameSurfaceFeatureBoxes', 'top', 'vision'),
                                              ('userPlaneFeatureBoxes', 'side', 'user')])
def test_verified_ruler_with_target_plane_measures_without_preferred_number_snap(field, view, source):
    target = [847, 296, 1245, 308]
    obs = caliper([368, 296, 766, 308], **{field: [target]})
    obs['features'] = [{'box': target, 'axis': 'x', 'edgeCheck': {'ok': True, 'ends': [850, 1241]}}]
    obs['view']['value'] = view
    check = checked(CALIPER, obs)
    design = {'parts': [{'id': 'p', 'name': 'plate', 'kind': 'custom', 'family': 'plate', 'params': [
        {'name': 'length_mm', 'source': 'missing', 'evidence': [{'imageId': 'v', 'box': target, 'axis': 'x'}]}]}],
        'assembly': {'instances': [{'id': 'i', 'partId': 'p'}]}}
    result = analyze(design, [{'id': 'v', 'observation': obs}])
    for r in (result, analyze(result['design'])):
        p = next(p for p in r['design']['parts'][0]['params'] if p['name'] == 'length_mm')
        sample, = p['measurement']['samples']
        assert sample['planeSource'] == source and not sample['lowConfidence']
        assert p['source'] == 'measured' and p['value'] != 50
        assert sample['rawSpanPx'] == 398 and sample['refinedSpanPx'] == 391
        assert p['value'] == pytest.approx(391 * 50 / (check['ticks'][1] - check['ticks'][0]))


@pytest.mark.parametrize('fault', ['oblique', 'wrong box', 'unobserved', 'wrong axis', 'ambiguous axis', 'text',
                                   'flat array', 'no check', 'no scale', 'no edges', 'failed edges', 'different feature box'])
def test_photo_plane_attestation_cannot_override_missing_or_ambiguous_evidence(fault):
    target = [847, 296, 1245, 308]
    obs = caliper([368, 296, 766, 308], sameSurfaceFeatureBoxes=[target], planar=True)
    obs['features'] = [{'box': target, 'axis': 'x', 'edgeCheck': {'ok': True, 'ends': [850, 1241]}}]
    ref = obs['scaleRefs'][0]
    checked(CALIPER, obs)
    if fault == 'oblique':
        obs['view']['value'] = 'isometric'
    elif fault == 'wrong box':
        ref['sameSurfaceFeatureBoxes'] = [[847, 296, 1246, 308]]
    elif fault == 'unobserved':
        obs['features'] = []
    elif fault == 'wrong axis':
        obs['features'][0]['axis'] = 'y'
    elif fault == 'ambiguous axis':
        obs['features'].append({'box': target, 'axis': 'y'})
    elif fault == 'text':
        obs['texts'].append({'box': target, 'text': '5'})
    elif fault == 'flat array':
        ref['sameSurfaceFeatureBoxes'] = target
    elif fault == 'no check':
        del ref['check']
    elif fault == 'no edges':
        del obs['features'][0]['edgeCheck']
    elif fault == 'failed edges':
        obs['features'][0]['edgeCheck'] = {'ok': False, 'reason': 'ambiguous boundary'}
    elif fault == 'different feature box':
        obs['features'][0]['box'] = [846, 296, 1245, 308]
    else:
        obs['scaleRefs'] = []
    _, p = spacer(obs, target)
    assert p['source'] == 'missing' and p.get('value') is None
    samples = p.get('measurement', {}).get('samples', [])
    if fault in ('no check', 'no scale', 'no edges', 'failed edges', 'unobserved', 'wrong axis', 'different feature box'):
        assert not samples
        if fault == 'failed edges':
            assert 'ambiguous boundary' in ' '.join(p['measurement']['rejected'])
    else:
        sample, = samples
        assert sample['lowConfidence'] and 'planeSource' not in sample


def test_an_unverified_photo_ruler_leaves_the_size_missing_and_asks_why():
    obs = caliper([368, 296, 526, 308], (0, 4), lengthMm=30)
    checked(CALIPER, obs)
    result, p = spacer(obs, [847, 296, 1253, 308])
    assert p["source"] == "missing" and p.get("value") is None and not p["measurement"]["samples"]
    gap = next(g for g in result["gaps"] if g["required"] and g["param"] == "outer_diameter_mm")
    assert gap["ruleId"] == "survey.scale_unverified" and "disagrees with the printed" in gap["message"]
    unchecked = caliper([368, 296, 766, 308], lengthMm=50)  # the model's own length, never checked
    _, p = spacer(unchecked, [847, 296, 1253, 308])
    assert p["source"] == "missing" and not p["measurement"]["samples"]
    assert "not checked against the image" in p["measurement"]["rejected"][0]


@pytest.mark.parametrize("move", ["none", "remote unit", "adjacent row", "conflicting rows", "wrong end row", "beyond rule"])
def test_same_photo_different_annotation_membership(move):
    obs = caliper([368, 296, 766, 308], planar=True)
    obs['features'] = [{'box': [847, 296, 1253, 308], 'axis': 'x', 'edgeCheck': {'ok': True, 'ends': [847, 1253]}}]
    texts = obs["texts"]
    texts[0]["text"], texts[1]["text"], texts[2]["text"] = "20", "70", "mm"
    # Counterfactual annotations, not OCR: all six observations use identical pixels and strings.
    if move == "remote unit":
        texts[2]["box"] = [1441, 600, 1468, 612]
    elif move == "adjacent row":
        texts[2]["box"] = [1441, 255, 1468, 268]
    elif move == "conflicting rows":
        texts[3]["box"] = [1456, 273, 1474, 286]
    elif move == "wrong end row":
        texts[1]["box"] = [751, 255, 761, 268]
    elif move == "beyond rule":
        texts[2]["box"] = [1920, 272, 1947, 284]
    c = checked(CALIPER, obs)
    result, p = spacer(obs, [847, 296, 1253, 308])
    assert p["source"] == "missing" and p.get("value") is None
    if move == "none":
        assert c["ok"] and c["lengthMm"] == 50 and "not independent OCR" in c["basis"]
        sample, = p["measurement"]["samples"]
        assert sample["lowConfidence"]
    else:
        assert not c["ok"] and not p["measurement"]["samples"]
        assert any(g["ruleId"] == "survey.scale_unverified" for g in result["gaps"])
