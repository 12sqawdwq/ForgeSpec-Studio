"""The rule library (data/rules/*.json): every rule's examples, its references to families,
params and interfaces, and the provenance it leaves on derived values and gaps."""

import json
from pathlib import Path

import pytest

from forgespec_geo import engine  # noqa: F401 - registers the functions the rule data calls
from forgespec_geo import rules as RL
from forgespec_geo.analysis import analyze
from forgespec_geo.families import FAMILIES, part_frames
from forgespec_geo.rules import expr

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "inline4_full.json").read_text(encoding="utf-8"))

INHERIT = RL.rules_of(RL.InheritRule)


@pytest.mark.parametrize("rule", INHERIT, ids=lambda r: r.id)
def test_inherit_rule_examples(rule):
    exprs = rule.expressions()
    for ex in rule.examples:
        for name, want in ex.expect.items():
            assert name in exprs, f"{rule.id}: example expects '{name}', which the rule does not derive"
            got = expr.evaluate(exprs[name], ex.source)
            if isinstance(want, (int, float)) and not isinstance(want, bool):
                assert got == pytest.approx(want), f"{rule.id}.{name}: {got} != {want}"
            else:
                assert got == want, f"{rule.id}.{name}: {got!r} != {want!r}"


def _params(family):
    return {p.name for p in FAMILIES[family].params}


def test_rules_reference_existing_families_params_and_interfaces():
    analyzed = analyze(FIXTURE)
    flat = analyzed["flat"]
    values = {p["family"]: {q["name"]: q["value"] for q in p["params"] if q["value"] is not None} for p in flat["parts"] if p["kind"] == "custom"}
    frames = {fam: set(part_frames(fam, v)) for fam, v in values.items()}

    def face(ref):
        assert ref.family in FAMILIES, ref
        assert ref.interface in frames[ref.family], f"{ref.family} has no interface '{ref.interface}'"

    for r in RL.library()[1]:
        if isinstance(r, RL.InheritRule):
            assert {r.family, r.from_family} <= set(FAMILIES), r.id
            assert set(r.expressions()) <= _params(r.family), f"{r.id} derives params {set(r.expressions()) - _params(r.family)} unknown to {r.family}"
            read = set().union(*(expr.names(t) for t in r.expressions().values()))
            assert read <= _params(r.from_family), f"{r.id} reads params {read - _params(r.from_family)} unknown to {r.from_family}"
            assert all(f in expr.FUNCTIONS or f in expr.BUILTINS for t in r.expressions().values() for f in expr.functions(t)), r.id
        elif isinstance(r, RL.BoltedJointRule):
            for side in (r.clearance, r.tapped):
                assert side.interface in FAMILIES[side.family].hole_interfaces, f"{r.id}: {side.family}.{side.interface}"
                assert {side.size_param, side.depth_param or side.size_param} <= _params(side.family), r.id
        elif isinstance(r, RL.MountFaceRule):
            face(r.face)
            face(r.onto)
        elif isinstance(r, RL.LayoutAxisRule):
            face(r.axis)


@pytest.mark.parametrize("text", ["__import__('os')", "a.b", "x[0]", "lambda: 1", "f(x=1)", "a if b else c", "a ** 2"])
def test_rule_expressions_reject_anything_but_arithmetic(text):
    with pytest.raises((ValueError, SyntaxError)):
        expr.compile_expr(text)


def test_missing_inputs_derive_nothing_and_or_falls_back():
    assert expr.evaluate("round(a + 0.5, 2)", {"a": "44.5"}) == 45.0
    assert expr.evaluate("a * 2", {}) is None
    assert expr.evaluate("a or 0.3 * b", {"b": 80}) == pytest.approx(24)
    assert expr.evaluate("a or 0.3 * b", {"a": 28, "b": 80}) == 28
    assert expr.evaluate("a or 0.3 * b", {}) is None


def test_derived_values_and_conflicts_name_their_rule():
    r = analyze(FIXTURE)
    cam = next(p for p in r["design"]["parts"] if p["id"] == "cam")
    assert next(p for p in cam["params"] if p["name"] == "length_mm")["rule"].endswith("[scheme.engine.camshaft_from_head]")
    d = json.loads(json.dumps(FIXTURE))
    next(p for p in d["parts"] if p["id"] == "head")["params"].append({"name": "width_mm", "value": 200, "source": "user"})
    gap = next(g for g in analyze(d)["gaps"] if g["id"] == "head:width_mm:conflict")
    assert gap["ruleId"] == "scheme.engine.head_follows_block"


def test_a_stated_clearance_hole_recommends_its_iso_273_thread():
    from forgespec_geo.analysis import analyze

    def p(name, value):
        return {"name": name, "label": name, "value": value, "source": "user", "required": False}

    design = {"name": "f", "assembly": {"id": "a", "name": "a", "instances": [{"id": "f", "partId": "f", "qty": 1}], "mates": []},
              "parts": [{"id": "f", "name": "flange", "kind": "custom", "family": "flange", "interfaces": [],
                         "params": [p("outer_diameter_mm", 120), p("thickness_mm", 16), p("bore_diameter_mm", 40), p("hole_count", 6),
                                    p("bolt_circle_diameter_mm", 90), p("clearance_diameter_mm", 11)]}]}
    (question,) = analyze(design)["questions"]
    assert [o["value"] for o in question["options"] if o.get("recommended")] == ["M10"]
    # The stated diameter survives the analysis, so the next analysis (after other edits) still sees it.
    flange = analyze(design)["design"]["parts"][0]
    assert {"name": "clearance_diameter_mm", "value": 11.0} in [{"name": p["name"], "value": p.get("value")} for p in flange["params"]]


def test_a_screw_fastened_to_a_holed_face_goes_through_its_holes():
    def p(name, value):
        return {"name": name, "label": name, "value": value, "source": "user", "required": False}

    design = {"name": "b", "assembly": {"id": "a", "name": "a", "instances": [{"id": "block_1", "partId": "block", "qty": 1}, {"id": "screw_1", "partId": "screw", "qty": 4}],
                                        "mates": [{"id": "m1", "a": {"instanceId": "block_1", "interface": "top"}, "b": {"instanceId": "screw_1", "interface": "head_seat"}, "type": "fastened"}]},
              "parts": [{"id": "block", "name": "block", "kind": "custom", "family": "block", "interfaces": [],
                         "params": [p("length_mm", 100), p("width_mm", 60), p("height_mm", 20), p("hole_pattern", "corners"), p("hole_size", "M6"),
                                    p("hole_type", "counterbore"), p("edge_distance_mm", 10), p("hole_count", 4)]},
                        {"id": "screw", "name": "screw", "kind": "standard", "interfaces": [],
                         "standard": {"standard": "ISO 4762", "designation": "M6x20"}, "params": [p("size", "M6"), p("length_mm", 20)]}]}
    r = analyze(design)
    assert r["errors"] == []
    assert r["design"]["assembly"]["mates"][0]["a"] == {"instanceId": "block_1", "interface": "holes"}


def test_an_unscaled_photo_reverse_survey_fills_typical_sizes_and_ignores_guesses():
    def p(name, value, source="user"):
        return {"name": name, "label": name, "value": value, "source": source, "required": False}

    def design(params, estimated):
        d = {"name": "rev", "assembly": {"id": "asm", "name": "rev",
             "instances": [{"id": "flange_1", "partId": "flange", "qty": 1}], "mates": []},
             "parts": [{"id": "flange", "name": "法兰", "kind": "custom", "family": "flange", "interfaces": [], "params": params}]}
        if estimated:
            d["estimated"] = True
        return d

    base = [p("hole_pattern", "bolt_circle"), p("hole_count", 4)]
    # estimate on: no required gaps, every dimension filled from the family typical, feature count kept.
    r = analyze(design(base, True))
    assert r["ready"] and not any(g["required"] for g in r["gaps"])
    vals = {q["name"]: q.get("value") for q in r["design"]["parts"][0]["params"]}
    assert vals["outer_diameter_mm"] == 120 and vals["thickness_mm"] == 16 and vals["bore_diameter_mm"] == 40
    assert vals["bolt_circle_diameter_mm"] == 90 and vals["hole_size"] == "M10" and vals["hole_count"] == 4
    # a dimension the model guessed is ignored, so the typical decides it.
    r2 = analyze(design(base + [p("outer_diameter_mm", 999, "default"), p("hole_size", "M20", "default")], True))
    vals2 = {q["name"]: q.get("value") for q in r2["design"]["parts"][0]["params"]}
    assert vals2["outer_diameter_mm"] == 120 and vals2["hole_size"] == "M10"
    # without the flag the missing dimensions are still required gaps (unchanged behaviour).
    assert any(g["required"] for g in analyze(design(base, False))["gaps"])
