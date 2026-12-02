"""Table-sized fittings and the public assembly check for their housing ports."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def assembly(fitting, wall_thread="M16x1.5", thickness=12, port="drain_port"):
    wall = custom("w", "housing_wall", length_mm=100, width_mm=80, thickness_mm=thickness,
                  **{port.replace("_port", "_thread"): wall_thread})
    return {"name": "Lubrication", "parts": [wall, fitting],
            "assembly": {"id": "a", "name": "Lubrication", "instances": [
                {"id": p["id"], "partId": p["id"], "qty": 1} for p in (wall, fitting)],
                "mates": [{"id": "m", "type": "coaxial", "a": {"instanceId": "w", "interface": port},
                           "b": {"instanceId": "f", "interface": "axis"}}]}}


@pytest.mark.parametrize("kind,params,expected", [
    ("drain_plug", {"thread": "M16x1.5"}, {"head_diameter_mm": 21, "thread_length_mm": 12, "hex_mm": 8}),
    ("oil_gauge", {"thread": "M16x1.5"}, {"head_diameter_mm": 22, "thread_length_mm": 8, "sight_diameter_mm": 10}),
    ("oil_cup", {"capacity_cm3": 25}, {"thread": "M14x1.5", "head_diameter_mm": 41, "height_mm": 34}),
])
def test_fittings_report_handbook_dimensions(kind, params, expected):
    result = analyze(assembly(custom("f", "lube_fitting", fitting=kind, **params)))
    values = {p["name"]: p["value"] for p in result["design"]["parts"][1]["params"]}
    assert {k: values[k] for k in expected} == expected


@pytest.mark.parametrize("params,field", [
    ({"thread": "M17x1.5"}, "thread"), ({"thread": "G1/2"}, "thread"),
    ({"fitting": "oil_cup", "capacity_cm3": 200, "cup_type": "A"}, "cup_type"),
])
def test_unavailable_fittings_raise_conflicts(params, field):
    result = analyze(assembly(custom("f", "lube_fitting", **params)))
    assert any(g["partId"] == "f" and g["param"] == field and g["required"] for g in result["gaps"])


@pytest.mark.parametrize("kind,thread,port,thickness,expected", [
    ("drain_plug", "M16x1.5", "drain_port", 6, "pass"),
    ("drain_plug", "M16x1.5", "drain_port", 5.9, "fail"),
    ("drain_plug", "M16", "drain_port", 12, "fail"),
    ("drain_plug", "M16x1.5", "gauge_port", 12, "fail"),
    ("oil_gauge", "M16x1.5", "gauge_port", 8, "pass"),
    ("oil_gauge", "M16x1.5", "gauge_port", 7.9, "fail"),
    ("oil_cup", "M16x1.5", "cup_port", 12, "pass"),
])
def test_port_check_detects_pitch_purpose_and_engagement(kind, thread, port, thickness, expected):
    spec = assembly(custom("f", "lube_fitting", fitting=kind, thread="M16x1.5"), thread, thickness, port)
    result = analyze(spec)
    assert not [g for g in result["gaps"] if g["required"]]
    built = build(result["design"])
    checks = {c["id"]: c for c in check(built["jobId"])}
    assert checks["m:thread_hole_size"]["status"] == expected
