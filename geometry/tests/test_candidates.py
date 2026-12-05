import pytest
from copy import deepcopy
from fastapi.testclient import TestClient

from forgespec_geo.build import standard_shape
from forgespec_geo.server import app
from forgespec_geo import candidates as catalog
from forgespec_geo.selection import compare_design
from test_linear_guides import design, rail


def candidates(**params):
    response = TestClient(app).get("/candidates", params=params)
    response.raise_for_status()
    return response.json()


def test_designation_evidence_and_generator():
    result = candidates(query="6307")
    bearing = next(hit for hit in result["exact"] if hit.get("family") == "ball_bearing")
    assert bearing["source"]["standard"] == "GB/T 276"
    assert bearing["row_key"] == "6307" and bearing["review_status"] == "checked" and bearing["has_generator"]
    assert bearing["dimensions"] == {"inner_diameter": 35, "outer_diameter": 80, "width": 21}
    shape = standard_shape({"standard": bearing, "params": [{"name": f"{k}_mm", "value": v} for k, v in bearing["dimensions"].items()]})
    assert shape.is_valid and tuple(shape.bounding_box().size) == pytest.approx((80, 80, 21), abs=1e-6)
    reference = next(hit for hit in result["exact"] if hit["standard"] == "JB/T 3162 support end")
    assert reference["has_generator"] is False


def test_named_standard_and_designation_are_constraints():
    empty = {"exact": [], "approximate": [], "total": 0, "truncated": False}
    for name in ("GB/T 5782", "GB/T 57830", "not DIN 933"):
        assert candidates(standard=name, designation="M6") == empty
    assert candidates(query="GB/T 5782") == empty
    assert candidates(standard="GB/T 5783", designation="M66") == empty
    assert candidates(standard="gb/t5783", designation="M6")["exact"][0]["standard"] == "ISO 4017"


def test_family_and_interface_filter_before_limit():
    result = candidates(query="guide rail", interfaces=["slide", "bolt_holes"])
    assert {f["family"] for f in result["approximate"]} == {"linear_rail", "linear_carriage"}
    assert not result["exact"] and not result["truncated"]
    assert all(f["has_generator"] and "slide" in f["interfaces"] for f in result["approximate"])
    limited = candidates(query="guide rail", interfaces="slide", limit=1)
    assert limited["truncated"] and limited["total"] == 2 and len(limited["approximate"]) == 1
    rail = candidates(query="guide rail", interfaces=["slide", "transverse"])
    assert [f["family"] for f in rail["approximate"]] == ["linear_rail"]
    assert candidates(query="guide rail", interfaces=["slide", "nonexistent"])["total"] == 0


def test_selection_is_order_independent_and_never_resolves_a_truncated_list(monkeypatch):
    raw = design([rail()])
    brief = 'A guide rail with slide and bolt_holes interfaces'
    first = compare_design(raw, brief)
    assert not first['selection']['chosen']
    assert [o['value'] for o in first['questions'][0]['options']] == ['linear_carriage', 'linear_rail']
    lookup = catalog.lookup
    def reversed_lookup(**kwargs):
        hits = lookup(**kwargs)
        hits['approximate'].reverse()
        return hits
    monkeypatch.setattr(catalog, 'lookup', reversed_lookup)
    assert compare_design(raw, brief)['questions'] == first['questions']
    monkeypatch.setattr(catalog, 'lookup', lambda **kw: lookup(**kw, limit=1))
    cut = compare_design(raw, brief)
    assert cut['selection']['chosen'] is None and not cut['questions'][0]['options']


def test_selected_bearing_keeps_placement_gap_and_catalog_dimensions():
    bearing = {'id': 'b', 'name': 'bearing', 'kind': 'standard', 'standard': {'standard': 'ISO 15', 'designation': '6307'}}
    raw = design([rail(), bearing])
    before = deepcopy(raw)
    result = compare_design(raw, '6307 bearing with bore 3.5 cm')
    assert raw == before
    assert result['selection']['chosen'] == {'family': 'ball_bearing', 'row': '6307'}
    assert not result['ready'] and not result['errors']
    assert any('not located' in q['text'] for q in result['questions'])
    assert all(not q['id'].startswith('selection:') for q in result['questions'])


def test_closed_brake_check_does_not_satisfy_release_clearance_without_probes():
    from test_lead_screws import part

    raw = design([part('brake-2', 'shoe_brake', diameter_mm=200, stock_mm=14, shoe_angle_deg=70, spring_turns=12, thruster_x_mm=240)])
    brief = 'Closed YWZ4-200/E23. Verify closed shoe contact.'
    client = TestClient(app)
    for extra in ('', ' Also verify release clearance in the released pose.'):
        a = client.post('/analyze', json={'brief': brief + extra, 'design': raw, 'requiredChecks': [{'requirementId': 'release-clearance', 'checkId': 'brake-2:shoe_contacts_wheel'}]}).json()
        assert a['ready'] and a['selection']['chosen']['family'] == 'shoe_brake'
        expected = [{'requirementId': 'closed-contact', 'checkId': 'brake-2:shoe_contacts_wheel'}]
        if extra:
            expected.append({'requirementId': 'release-clearance', 'checkId': None})
        assert a['requiredChecks'] == expected
