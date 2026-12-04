"""Public spring analysis/build contracts and working-length boundaries."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import JOBS, build, check


def spring(**params):
    values = dict(wire_diameter_mm=2, mean_diameter_mm=16, active_coils=8, free_length_mm=40)
    values.update(params)
    return {"id": "s", "name": "spring", "kind": "custom", "family": "helical_spring", "material": "spring steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in values.items()]}


def design(part):
    return {"name": "Spring", "parts": [part], "assembly": {"id": "a", "name": "Spring",
            "instances": [{"id": "s", "partId": "s", "qty": 1}], "mates": []}}


def test_table_provenance_and_custom_dimensions_are_separate():
    result = analyze(design(spring()))
    assert result["ready"], result
    values = {p["name"]: p for p in result["design"]["parts"][0]["params"]}
    assert values["mandrel_max_mm"]["value"] == 12
    assert values["mandrel_max_mm"]["source"] == "standard"
    assert values["wire_diameter_mm"]["source"] == "user"
    custom = analyze(design(spring(dimension_mode="custom", wire_diameter_mm=1.5, mean_diameter_mm=12, spring_type="extension")))
    assert custom["ready"], custom
    assert not [p for p in custom["design"]["parts"][0]["params"] if p["source"] == "standard"]


def test_empty_ground_spring_returns_a_build_error():
    result = build(design(spring(spring_type="compression", dimension_mode="custom", free_length_mm=30)))
    assert not result["ok"] and "helical_spring" in result["errors"][0] and "no solid" in result["errors"][0]


@pytest.mark.parametrize("params,field", [
    ({"wire_diameter_mm": 1.5}, "wire_diameter_mm"),
    ({"mean_diameter_mm": 14}, "mean_diameter_mm"),
    ({"active_coils": 11}, "active_coils"),
    ({"active_coils": 2.25}, "active_coils"),
    ({"free_length_mm": 19}, "free_length_mm"),
    ({"dimension_mode": "custom", "mean_diameter_mm": 5}, "mean_diameter_mm"),
])
def test_invalid_selections_are_not_replaced(params, field):
    result = analyze(design(spring(**params)))
    assert not result["ready"]
    assert any(g["param"] == field and g["required"] for g in result["gaps"])
    assert next(p["value"] for p in result["design"]["parts"][0]["params"] if p["name"] == field) == params[field]


@pytest.mark.parametrize("kind,params", [
    ("compression", {}),
    ("extension", {"dimension_mode": "custom", "wire_diameter_mm": 1.5, "mean_diameter_mm": 12}),
    ("torsion", {"mean_diameter_mm": 20, "active_coils": 4, "leg_length_mm": 30}),
])
def test_swept_springs_keep_coils_and_end_features(kind, params):
    built = build(design(spring(spring_type=kind, **params)))
    assert built["ok"], built
    shape = JOBS[built["jobId"]].shapes["s"]
    assert shape.is_valid and len(shape.solids()) == 1
    assert shape.volume > 400
    box = shape.bounding_box()
    if kind == "torsion":
        assert box.size.Y > 59 and box.size.X > 21 and box.size.Z > 11
    if kind == "compression":
        assert box.min.Z == pytest.approx(0, abs=1e-5)
        assert box.max.Z == pytest.approx(40, abs=1e-5)
    checks = check(built["jobId"])
    assert not [c for c in checks if c["status"] == "fail"], checks


@pytest.mark.parametrize("working,status", [(19, "fail"), (19.1, "pass"), (41, "fail")])
def test_installed_length_checks_solid_and_free_limits(working, status):
    built = build(design(spring(working_length_mm=working)))
    assert built["ok"], built
    checks = {c["id"]: c for c in check(built["jobId"])}
    assert checks["s:free_length"]["status"] == status


@pytest.mark.parametrize("diameter,status", [(12, "pass"), (12.1, "fail")])
def test_mated_guide_uses_table_limit_not_only_nominal_bore(diameter, status):
    spec = design(spring())
    spec["parts"].append({"id": "g", "name": "guide", "kind": "custom", "family": "shaft", "material": "steel",
                          "params": [{"name": "diameter_mm", "value": diameter, "source": "user"},
                                     {"name": "length_mm", "value": 50, "source": "user"}]})
    spec["assembly"]["instances"].append({"id": "g", "partId": "g", "qty": 1})
    spec["assembly"]["mates"].append({"id": "m", "type": "coaxial", "a": {"instanceId": "s", "interface": "axis"},
                                        "b": {"instanceId": "g", "interface": "axis"}})
    built = build(spec)
    assert built["ok"], built
    checks = {c["id"]: c for c in check(built["jobId"])}
    assert checks["m:guide_clearance"]["status"] == status


def stacked(family, **params):
    return {"id": "s", "name": family, "kind": "custom", "family": family, "material": "spring steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


@pytest.mark.parametrize("groups,nested,height", [(6, 1, 24.6), (1, 6, 19.1), (3, 2, 21.3)])
def test_disc_stack_counts_height_and_no_internal_overlap(groups, nested, height):
    built = build(design(stacked("disc_spring", designation="A50", series_groups=groups, parallel_count=nested)))
    assert built["ok"], built
    shape = JOBS[built["jobId"]].shapes["s"]
    assert len(shape.solids()) == groups * nested
    assert shape.bounding_box().size.Z == pytest.approx(height)
    checks = check(built["jobId"])
    assert not [c for c in checks if c["status"] == "fail"], checks


@pytest.mark.parametrize("params,field", [({"designation": "B50"}, "designation"),
    ({"inner_diameter_mm": 25}, "inner_diameter_mm"), ({"series_groups": 1.5}, "series_groups")])
def test_disc_selection_conflicts_preserve_request(params, field):
    values = {"designation": "A50", **params}
    result = analyze(design(stacked("disc_spring", **values)))
    assert not result["ready"]
    assert any(g["param"] == field and g["required"] for g in result["gaps"])


@pytest.mark.parametrize("diameter,status", [(25, "pass"), (25.1, "fail")])
def test_disc_guide_checks_actual_mated_shaft(diameter, status):
    spec = design(stacked("disc_spring", designation="A50", series_groups=6))
    guide = stacked("shaft", diameter_mm=diameter, length_mm=30)
    guide["id"] = "g"
    spec["parts"].append(guide)
    spec["assembly"]["instances"].append({"id": "g", "partId": "g", "qty": 1})
    spec["assembly"]["mates"].append({"id": "m", "type": "coaxial", "a": {"instanceId": "s", "interface": "axis"},
                                        "b": {"instanceId": "g", "interface": "axis"}})
    built = build(spec)
    assert built["ok"], built
    assert next(c for c in check(built["jobId"]) if c["id"] == "m:guide_clearance")["status"] == status


LEAF = dict(length_mm=1000, width_mm=60, thickness_mm=7, camber_mm=80, eye_bore_mm=30,
            leaf_step_mm=160, bolt_diameter_mm=10, leaf_count=5)


def test_leaf_pack_has_five_leaves_eyes_bolt_and_no_interference():
    built = build(design(stacked("leaf_spring", **LEAF)))
    assert built["ok"], built
    shape = JOBS[built["jobId"]].shapes["s"]
    assert len(shape.solids()) == 6  # five leaves plus the centre bolt
    assert shape.bounding_box().size.X > 1040
    checks = check(built["jobId"])
    assert not [c for c in checks if c["status"] == "fail"], checks
    analyzed = analyze(design(stacked("leaf_spring", **LEAF)))
    values = {p["name"]: p for p in analyzed["design"]["parts"][0]["params"]}
    assert values["length_mm"]["source"] == "user"
    assert values["table_thickness_mm"]["source"] == "standard"
    assert values["table_thickness_mm"]["value"] == 7


def test_leaf_custom_section_does_not_borrow_standard_properties():
    values = {**LEAF, "width_mm": 61}
    table = analyze(design(stacked("leaf_spring", **values)))
    assert not table["ready"]
    custom = analyze(design(stacked("leaf_spring", **values, dimension_mode="custom")))
    assert custom["ready"], custom
    assert not [p for p in custom["design"]["parts"][0]["params"] if p["source"] == "standard"]


def test_leaf_missing_camber_is_not_silently_inferred():
    values = {k: v for k, v in LEAF.items() if k != "camber_mm"}
    result = analyze(design(stacked("leaf_spring", **values)))
    assert not result["ready"]
    assert any(g["param"] == "camber_mm" and g["required"] for g in result["gaps"])
