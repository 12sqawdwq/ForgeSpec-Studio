import math

import pytest

from forgespec_geo import library
from forgespec_geo.analysis import analyze
from forgespec_geo.families import generate
from forgespec_geo.build import build, check
from test_lead_screws import design, gaps, part


@pytest.mark.parametrize('s',[r['designation'] for r in library.rows('Steel sections')])
def test_straight_profile(s):
    shape = generate('steel_profile',dict(section=s,length_mm=385))
    assert shape.is_valid and shape.bounding_box().size.X == pytest.approx(385)


def test_channel_web_holes_remove_five_through_cylinders():
    v = dict(section='[10',length_mm=1500)
    plain = generate('steel_profile',v)
    drilled = generate('steel_profile',dict(v,hole_pitch_mm=300,hole_diameter_mm=13))
    assert plain.volume-drilled.volume == pytest.approx(5 * math.pi * 6.5**2 * 5.3)
    for x in (150,450,750,1050,1350):
        assert not drilled.is_inside((x,2,50)) and drilled.is_inside((x+7,2,50))


@pytest.mark.parametrize('kind,v',[('angle_frame',dict(section='L50x5',length_mm=600,width_mm=400)),
    ('tube_frame',dict(section='50x50x3',length_mm=1200,width_mm=800,height_mm=700,plate_mm=10,extension_mm=35,pad_mm=12,stem_diameter_mm=20,pad_diameter_mm=48))])
def test_weld_contacts_and_envelope(kind,v):
    b=build(design([part('f',kind,**v)])); assert b['ok'], b
    results={c['id']:c['status'] for c in check(b['jobId'])}
    assert all(results['f:'+k]=='pass' for k in ('weld_joints_closed','no_interference','bbox','brep'))


def test_unlisted_section_conflicts():
    assert gaps(analyze(design([part('f','angle_frame',section='L51x5',length_mm=600,width_mm=400)])),'section')
