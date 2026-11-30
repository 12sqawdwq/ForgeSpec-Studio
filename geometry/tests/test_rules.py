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
