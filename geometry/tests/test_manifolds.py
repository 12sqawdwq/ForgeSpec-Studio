"""Valve manifolds: the ISO 4401 face comes from handbook p572, channels keep their wall, and
blocks too small for the drilled channels raise conflicts."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check
from forgespec_geo.families import generate, hole_sets
from test_lead_screws import design, gaps, part


def block(**extra):
    return part("m", "valve_manifold", **{"size": "03", "length_mm": 120, "width_mm": 100, "height_mm": 80, **extra})


def test_brief_block_builds_and_passes_its_checks():
    built = build(design([block()]))
    assert built["ok"], built
    checks = {c["id"]: c for c in check(built["jobId"])}
    assert checks["m:ports_from_standard"]["status"] == "pass"
    assert checks["m:channels_min_wall"]["status"] == "pass"
    # B channel (30.2, 15.5) to the P drilling (21.5, 25.9): hypot(8.7, 10.4) - 3 - 3
    assert "7.56 mm at B-P" in checks["m:channels_min_wall"]["message"]


def test_face_pattern_and_bolts():
    holes = hole_sets("valve_manifold", {"size": "03", "length_mm": 90, "width_mm": 70, "height_mm": 40})["bolt_holes"]
    assert holes.size == "M5" and holes.type == "tapped"
    xs = sorted({round(p[0][0], 3) for p in holes.pts})
    ys = sorted({round(p[0][1], 3) for p in holes.pts})
    assert xs == [-20.25, 20.25] and ys == [-16.25, -15.5, 15.5, 16.25]


@pytest.mark.parametrize("extra,field", [({"size": "04"}, "size"), ({"length_mm": 40, "width_mm": 40}, "length_mm"),
                                         ({"side_port": "M15x1"}, "side_port"), ({"channel_depth_mm": 4}, "channel_depth_mm")])
def test_conflicts(extra, field):
    result = analyze(design([block(**extra)]))
    assert not result["ready"] and gaps(result, field)


def test_wall_limit_is_a_boundary():
    # size 05: A channel at x 16.7 runs past the T drilling at x 3.2: 13.5 - 5.5 - 5.5 = 2.5 mm
    assert analyze(design([block(size="05", min_wall_mm=2.5)]))["ready"]
    assert gaps(analyze(design([block(size="05", min_wall_mm=2.6)])), "min_wall_mm")


@pytest.mark.parametrize("size", ["03", "05", "05-II"])
def test_every_size_is_one_valid_solid(size):
    shape = generate("valve_manifold", {"size": size, "length_mm": 120, "width_mm": 100, "height_mm": 80, "side_port": "M14x1.5"})
    assert shape.is_valid and len(shape.solids()) == 1


def test_side_ports_on_a_shared_face_must_not_overlap():
    # size 05 sends A and B to the same face 20.6 mm apart: M22x1.5 bores (d1 22) would merge, M14x1.5 fit
    assert gaps(analyze(design([block(size="05", side_port="M22x1.5")])), "min_wall_mm")
    assert analyze(design([block(size="05", side_port="M14x1.5")]))["ready"]


def test_p21_evidence_follows_the_cavity_and_the_external_hookup():
    from build123d import Box, Pos
    from tools.p21_acceptance import DIAGRAM, HOOKUP, measure

    body = generate('valve_manifold', dict(size='03', length_mm=120, width_mm=100, height_mm=80))
    assert body.is_valid and len(body.solids()) == 1

    def observations(shape=body, hookup=HOOKUP, diagram=DIAGRAM, **kwargs):
        return {e['requirementId']: e for e in measure(shape, hookup, diagram, **kwargs)['evidence']}

    positive = observations()
    assert positive['web']['observed'] == pytest.approx(7.55913, abs=0.00001)
    assert [positive[p]['observed'] for p in 'PTAB'] == ['supply', 'reservoir', 'cylinder cap', 'cylinder rod']
    crossed = observations(hookup={**HOOKUP, '-Y': 'reservoir', '+Y': 'supply'})
    assert [p for p in positive if positive[p] != crossed[p]] == ['P', 'T']
    assert [crossed[p]['observed'] for p in 'PT'] == ['reservoir', 'supply']
    missing = observations(diagram=None)
    assert {p for p in missing if 'missing' in missing[p]} == set('PTAB')
    for kwargs, key in [({'scaled': False}, 'fasteners'), ({'oriented': False}, 'normal')]:
        incomplete = observations(**kwargs)
        assert 'missing' in incomplete[key] and 'missing' in incomplete['P']
        assert incomplete['isolation']['observed'] is True

    # A plug between the unchanged P inlet and outlet defeats a name- or rim-only trace.
    plugged = observations(body + Pos(1.25, -30, 40) * Box(8, 2, 8))
    assert plugged['fasteners'] == positive['fasteners'] and plugged['openings'] == positive['openings']
    assert plugged['P']['observed'] == 'disconnected' and plugged['isolation']['observed'] is False
