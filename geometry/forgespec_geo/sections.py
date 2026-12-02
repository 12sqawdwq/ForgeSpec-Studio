"""Nominal sections along X. Rolled fillets and tube bend radii are omitted."""

from . import library
from .mechanisms import DOWN, PX, UP, Frame

TABLE = "Steel sections"


def row(v):
    return library.get(TABLE, v['section'])


def member(v, length):
    from build123d import Plane, Polygon, extrude

    s = row(v)
    b, h, d = s['b'], s['h'], s['d']
    if 't' in s:
        root, toe = s['t'] + (b-d)/20, s['t'] - (b-d)/20
        pts = [(0,0),(b,0),(b,toe),(d,root),(d,h-root),(b,h-toe),(b,h),(0,h)]
    elif 'r' in s:
        pts = [(0,0),(b,0),(b,d),(d,d),(d,h),(0,h)]
    else:
        pts = [(0,0),(b,0),(b,h),(0,h)]
    face = Plane.YZ * Polygon(*pts, align=None)
    if 'r' not in s:
        face -= Plane.YZ * Polygon((d,d),(b-d,d),(b-d,h-d),(d,h-d),align=None)
    return extrude(face, amount=length)


def holes(v):
    if not v.get('hole_pitch_mm'):
        return []
    p, L = v['hole_pitch_mm'], v['length_mm']
    n = int((L-v['hole_diameter_mm'])//p)+1
    return [(L-(n-1)*p)/2+i*p for i in range(n)]


def profile(v):
    from build123d import Cylinder, Pos, Rot

    body = member(v, v['length_mm'])
    s = row(v)
    for x in holes(v):
        body -= Pos(x,s['d']/2,s['h']/2)*Rot(90,0,0)*Cylinder(v['hole_diameter_mm']/2,s['d']+2)
    return body


def frame(v):
    from build123d import Box, Compound, Cylinder, Polygon, Pos, Rot, extrude

    L, W = v['length_mm'], v['width_mm']
    b = row(v)['b']
    tube = 'height_mm' in v and v['height_mm'] is not None
    z = v['height_mm']-v['plate_mm']-b if tube else 0
    bars = []
    for span,x,y,angle in [(L,0,0,0),(W,L,0,90),(L,L,W,180),(W,0,W,270)]:
        trim = extrude(Polygon((0,0),(span,0),(span-b,b),(b,b),align=None),amount=b)
        bars.append(Pos(x,y,z)*Rot(0,0,angle)*(member(v,span) & trim))
    if tube:
        ext, pad, dia = v['extension_mm'], v['pad_mm'], v['stem_diameter_mm']
        for x in [b/2,L-b/2]:
            for y in [b/2,W-b/2]:
                # Simplification: a flat welded insert closes the tube and seats the plain stem.
                insert = row(v)['d']
                bars += [Pos(x+b/2,y-b/2,pad+ext+insert)*Rot(0,-90,0)*member(v,z-pad-ext-insert),
                         Pos(x,y,pad+ext+insert/2)*Box(b,b,insert),
                         Pos(x,y,pad/2)*Cylinder(v['pad_diameter_mm']/2,pad),
                         Pos(x,y,pad+ext/2)*Cylinder(dia/2,ext)]
        bars.append(Pos(L/2,W/2,z+b+v['plate_mm']/2)*Box(L,W,v['plate_mm']))
    return Compound(children=bars)


def specs(P,M):
    def make(kind):
        straight, tube = kind=='steel_profile', kind=='tube_frame'
        params = [P('section','Section',None,'str',required=True),P('length_mm','Outside length',required=True)]
        if straight:
            params += [P('hole_pitch_mm','Web hole pitch'),P('hole_diameter_mm','Web hole diameter')]
        else:
            params += [P('width_mm','Outside width',required=True)]
        if tube:
            params += [P(k,s,required=True) for k,s in [('height_mm','Floor to plate top'),('plate_mm','Top plate thickness'),('extension_mm','Exposed foot stem'),('stem_diameter_mm','Foot stem diameter'),('pad_mm','Pad thickness'),('pad_diameter_mm','Pad diameter')]]
        def conflicts(v):
            opts = [r['designation'] for r in library.rows(TABLE) if straight or (('r' not in r) if tube else r['designation'].startswith('L'))]
            if v.get('section') and v['section'] not in opts:
                return [('section','Select a checked section',[(k,k,i==0) for i,k in enumerate(opts)])]
            if not v.get('section'):
                return []
            s = row(v)
            if straight and (v.get('hole_pitch_mm') or v.get('hole_diameter_mm')):
                for key in ['hole_pitch_mm','hole_diameter_mm']:
                    if not v.get(key):
                        return [(key,'Both web hole diameter and pitch are required',[])]
                if 't' not in s or not 0<v['hole_diameter_mm']<min(v['hole_pitch_mm'],s['h']-2*s.get('t',0),v.get('length_mm') or float('inf')):
                    return [('hole_diameter_mm','Holes must fit a channel web without overlapping',[])]
            if not straight and min(v.get('width_mm') or float('inf'),v.get('length_mm') or float('inf')) <= 2*s['b']:
                return [('section','Frame dimensions must exceed two section widths',[])]
            if tube and all(v.get(p.name) is not None for p in params):
                if v['height_mm'] <= sum(v[k] for k in ('plate_mm','extension_mm','pad_mm'))+s['b']+s['d'] or not 0<v['stem_diameter_mm']<=v['pad_diameter_mm']<=s['b']:
                    return [('extension_mm','Legs require positive clearance and pads within the frame envelope',[])]
            return []
        def bbox(v):
            return v['length_mm'], row(v)['b'] if straight else v['width_mm'], v['height_mm'] if tube else row(v)['h']
        def frames(v):
            l,w,h=bbox(v)
            if straight:
                return {'start':('plane',[Frame((0,row(v)['d']/2,h/2),(-1,0,0),UP)]),'end':('plane',[Frame((l,row(v)['d']/2,h/2),PX,UP)]), 'web_holes':('hole',[Frame((x,0,h/2),(0,-1,0),UP) for x in holes(v)])}
            b=row(v)['b']
            return {'mount':('plane',[Frame((l/2,w/2 if tube else b/2,h if tube else row(v)['d']),UP,PX)]),'floor':('plane',[Frame((b/2,b/2,0),DOWN,PX)])}
        return M(kind,params,frames,profile if straight else frame,bbox,'Nominal sharp corners; centered web hole row. Frame welds shown as contact faces, adjustable feet as plain stems and pads without threads.',conflicts=conflicts)
    return {k:make(k) for k in ('steel_profile','angle_frame','tube_frame')}
