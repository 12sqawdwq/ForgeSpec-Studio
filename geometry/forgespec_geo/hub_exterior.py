"""Photo-scale envelope of a wheel flange and four-ear housing, not a bearing design."""
import math

from .mechanisms import DOWN, PX, UP, Frame

FLANGE_TRACE = [(167, 260), (200, 240), (280, 225), (330, 220), (450, 212), (560, 207), (660, 225), (760, 250),
                (820, 270), (840, 295), (845, 340), (830, 365), (810, 390), (800, 450), (775, 520), (765, 600),
                (780, 640), (795, 665), (800, 700), (780, 750), (745, 775), (710, 777), (450, 778), (245, 775),
                (205, 765), (180, 740), (162, 710), (165, 665), (185, 625), (192, 560), (190, 500), (185, 440),
                (170, 405), (155, 385), (130, 350), (127, 335), (128, 300), (140, 275)]
FLANGE_HOLES = [(205, 327, 45), (770, 330, 42), (245, 697, 40), (725, 695, 42)]


def metal(v):
    from build123d import Align, Cylinder, Face, Location, SlotCenterToCenter, Spline, Wire, extrude

    d = v['outer_diameter_mm']
    r = d / 2
    pitch = v['wheel_pitch_ratio'] * r
    ear_pitch = v['ear_pitch_ratio'] * r
    t, neck, ear_t = d * .044, d * v['neck_height_ratio'], d * .052

    def cylinder(radius, height, x=0, y=0, z=0):
        return Location((x, y, z)) * Cylinder(radius, height, align=(Align.CENTER, Align.CENTER, Align.MIN))

    base = cylinder(r, t)
    for i in range(4):
        angle = i * math.pi / 2
        x, y = pitch * math.cos(angle), pitch * math.sin(angle)
        rib = SlotCenterToCenter(pitch, .18*d, rotation=i*90)
        base += Location((x/2, y/2, t)) * extrude(rib, amount=.013*d)
        base -= cylinder(.043*d, t+.013*d, x, y)
    for angle, size in ((45, .10), (225, .10), (135, .05)):
        a = math.radians(angle)
        base -= cylinder(size*d, t, .72*r*math.cos(a), .72*r*math.sin(a))
    base += cylinder(.25*d, .04*d, z=t)
    base += cylinder(.234*d, neck, z=t)
    # Wheel side: a raised pilot ring around a recessed seat with a deeper central cup.
    base += cylinder(.2*d, .06*d, z=-.06*d)
    base -= cylinder(.15*d, .05*d, z=-.06*d)
    base -= cylinder(.085*d, .11*d, z=-.06*d)

    # Housing flange traced from the cover-side reference photo (axis at px (488, 483), 830 px = flange
    # diameter, image y down). The plate is an irregular quadrilateral: sloped top edge, straight bottom
    # edge, unequal waists, and four ear holes that do not share a pitch circle.
    k = v['ear_pitch_ratio'] / .82
    px = lambda X, Y: ((X - 488) / 830 * d * k, -(Y - 483) / 830 * d * k)
    outline = [px(*p) for p in reversed(FLANGE_TRACE)]  # counter-clockwise so the face normal is +Z
    ears = Location((0, 0, t+neck)) * extrude(Face(Wire(Spline(*outline, periodic=True))), amount=ear_t)
    for X, Y, R in FLANGE_HOLES:
        x, y = px(X, Y)
        ears -= cylinder(R / 830 * d * k, ear_t, x, y, t+neck)
    base += ears
    base += cylinder(.282*d, .028*d, z=t+neck+ear_t)
    base += cylinder(.267*d, .035*d, z=t+neck+ear_t+.028*d)
    return base


def cover(v):
    from build123d import Align, Cylinder, Location, RectangleRounded, extrude

    d = v['cover_diameter_mm']
    align = (Align.CENTER, Align.CENTER, Align.MIN)
    lid = Cylinder(d/2, .45*d, align=align)
    lid += Location((0, -.22*d, .45*d)) * Cylinder(.16*d, .06*d, align=align)
    mouth = RectangleRounded(.24*d, .18*d, .045*d) - RectangleRounded(.19*d, .13*d, .03*d)
    return lid + Location((0, -.22*d, .51*d)) * extrude(mouth, amount=.34*d)


def stud(v):
    from build123d import Align, Cylinder

    d = v['flange_diameter_mm']
    return (Cylinder(.042*d, .215*d, align=(Align.CENTER, Align.CENTER, Align.MAX))
            + Cylinder(.067*d, .023*d, align=(Align.CENTER, Align.CENTER, Align.MIN)))


def specs(P, M):
    return {'four_ear_hub_envelope': M('Four-ear wheel hub exterior (estimated, no internals)', [
        P('outer_diameter_mm', 'Wheel flange diameter', required=True),
        P('wheel_pitch_ratio', 'Wheel stud PCD / flange diameter', None, default=.76),
        P('ear_pitch_ratio', 'Mounting ear PCD / flange diameter', None, default=.82),
        P('neck_height_ratio', 'Exposed neck height / flange diameter', None, default=.40),
    ], lambda v: {'axis': ('axis', [Frame((0, 0, 0), UP, PX)]), 'wheel_face': ('plane', [Frame((0, 0, 0), DOWN, PX)]),
                  'stud_seats': ('plane', [Frame((x*v['wheel_pitch_ratio']*v['outer_diameter_mm']/2, y*v['wheel_pitch_ratio']*v['outer_diameter_mm']/2, .057*v['outer_diameter_mm']), UP, PX) for x, y in ((1,0),(0,1),(-1,0),(0,-1))]),
                  'cover_seat': ('plane', [Frame((0, 0, v['outer_diameter_mm']*(.159+v['neck_height_ratio'])), UP, PX)])},
        metal, lambda v: (None, None, v['outer_diameter_mm'] * (.219 + v['neck_height_ratio'])),
        'External reference envelope only. Four ears on the housing side; four stud seats and asymmetric access holes on the wheel side. No inferred raceways, fits, seals or sensor contacts.'),
        'wheel_stud_envelope': M('Wheel stud exterior (unthreaded)', [P('flange_diameter_mm', 'Reference wheel flange diameter', required=True)],
            lambda v: {'head_seat': ('plane', [Frame((0, 0, 0), DOWN, PX)])}, stud, lambda v: (None, None, .238*v['flange_diameter_mm']),
            'Illustrative head and shank, not a specified thread or press fit.'),
        'hub_socket_cover': M('Round cover with upright open socket (exterior only)', [P('cover_diameter_mm', 'Cover outside diameter', required=True)],
            lambda v: {'mount': ('plane', [Frame((0, 0, 0), DOWN, PX)])}, cover, lambda v: (None, None, .85*v['cover_diameter_mm']),
            'Illustrative cover and hollow connector shell. No electrical contacts or internal sensor geometry.')}
