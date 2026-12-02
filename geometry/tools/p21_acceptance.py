"""Offline #146 fixture. Export a frozen case and observations for the #144 gate."""

import argparse
import json
from itertools import combinations
from pathlib import Path

from build123d import Axis, Box, GeomType, Pos, Vector

from forgespec_geo.families import generate


# Independent mating drawing: handbook vol. 5 p572, ISO 4401-03. At F1,
# drawing +x is block +X, +y is block -Y, outward +z is block -Z.
FASTENERS = [(0, 0), (40.5, -0.75), (40.5, 31.75), (0, 31)]
OPENINGS = [(21.5, 25.9), (21.5, 5.1), (12.7, 15.5), (30.2, 15.5)]
DIAGRAM = dict(zip('PTAB', OPENINGS))
EXPECTED = {'P': 'supply', 'T': 'reservoir', 'A': 'cylinder cap', 'B': 'cylinder rod'}
HOOKUP = {'-Y': 'supply', '+Y': 'reservoir', '-X': 'cylinder cap', '+X': 'cylinder rod'}
CASE = 'P21-manifold'


def requirements():
    rows = []

    def add(id, target, unit, basis, expected):
        rows.append(dict(id=id, target=target, condition='fixed block, valve diagram seated at F1',
                         unit=unit, basis=basis, expected=expected))

    drawing = 'F1-oriented ISO 4401-03 mating drawing, handbook vol. 5 p572; nominal CAD tolerance only'
    for group in ('fasteners', 'openings'):
        add(group, f'{group} / block drilling rims', 'mm', drawing, {'min': 0, 'max': 0.001})
    add('plane', 'valve sealing plane / block top', 'mm', drawing, {'min': 0, 'max': 0.001})
    add('normal', 'valve outward normal / block top', 'dot', drawing, {'min': -1, 'max': -0.999999})
    add('isolation', 'four face ports / side exits and fasteners', 'boolean',
        'fixture: four separate one-inlet one-outlet passages and four blind tapped bores', {'equals': True})
    add('web', 'separate drilling voids', 'mm', 'nominal B-P web: hypot(8.7, 10.4) minus two 3 mm radii, rounded to 0.01 mm',
        {'min': 7.555, 'max': 7.565})
    for port, destination in EXPECTED.items():
        add(port, f'mating valve {port} / external endpoint', 'endpoint', 'fixed fixture service assignment', {'equals': destination})
    return {'id': CASE, 'requirements': rows}


def world(x, y):
    return Vector(x - 20.25, 15.5 - y, 80)


def measure(body, hookup, diagram, *, scaled=True, oriented=True):
    rows = []

    def record(id, observed, unit, source):
        rows.append(dict(requirementId=id, observed=observed, unit=unit, source=source))

    def missing(id, question):
        rows.append(dict(requirementId=id, missing=question))

    top = body.faces().filter_by(GeomType.PLANE).sort_by(Axis.Z)[-1]
    circles = [e for e in top.edges() if e.geom_type == GeomType.CIRCLE]
    for group, points, radius in [('fasteners', FASTENERS, 2.1), ('openings', OPENINGS, 3)]:
        rims = [e.arc_center for e in circles if abs(e.radius - radius) < 1e-6]
        if not scaled:
            missing(group, 'Supply a dimensioned mating drawing or a calibrated scale.')
        elif not oriented:
            missing(group, 'Identify the seal-facing side to orient the mating drawing.')
        elif len(rims) != len(points):
            missing(group, f'Cannot match {len(points)} required rims; found {len(rims)} at radius {radius} mm.')
        else:
            error = max(min((world(*p) - rim).length for rim in rims) for p in points)
            record(group, error, 'mm', 'maximum 3D rim centre error on final planar face against transformed drawing')
    if oriented:
        record('plane', abs((top.center() - world(0, 0)).dot(top.normal_at())), 'mm', 'F1 distance to final planar face')
        record('normal', top.normal_at().dot(Vector(0, 0, -1)), 'dot', 'final face normal versus mating datum outward +z')
    else:
        for id in ('normal', 'plane'):
            missing(id, 'Identify the seal-facing side and provide its oriented datum or section.')

    # Each connected solid in stock minus the finished B-rep is one drilling cavity.
    stock = Pos(0, 0, 40) * Box(120, 100, 80)
    voids = (stock - body).solids()
    routes = {}
    isolated = len(voids) == 8
    for void in voids:
        inlets = [p for p in OPENINGS if void.is_inside(world(*p) - Vector(0, 0, 0.01))]
        bolts = [p for p in FASTENERS if void.is_inside(world(*p) - Vector(0, 0, 0.01))]
        exits = []
        for face in void.faces().filter_by(GeomType.PLANE):
            p = face.center()
            for coord, limit, axis in [(p.X, 60, 'X'), (p.Y, 50, 'Y')]:
                if abs(abs(coord) - limit) < 1e-6:
                    exits.append(('+' if coord > 0 else '-') + axis)
        isolated &= (len(inlets), len(exits), len(bolts)) in ((1, 1, 0), (0, 0, 1))
        for p in inlets:
            routes[p] = exits
    record('isolation', isolated and len(routes) == 4, 'boolean', 'stock minus finished solid: inlet and outlet membership per cavity')
    if len(voids) >= 2:
        record('web', min(a.distance_to(b) for a, b in combinations(voids, 2)), 'mm', 'minimum B-rep distance between distinct drilling cavities')
    for port in EXPECTED:
        if not diagram or port not in diagram:
            missing(port, 'Supply a labelled mating valve port diagram tied to F1.')
        elif not (oriented and scaled):
            missing(port, 'Supply a scaled port diagram with the seal-facing side identified.')
        else:
            exits = routes.get(diagram[port], [])
            record(port, ', '.join(hookup[e] for e in sorted(exits)) or 'disconnected', 'endpoint',
                   f'{port} at {diagram[port]} -> connected cavity -> {exits} -> external hookup')
    return {'caseId': CASE, 'evidence': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    args.directory.mkdir(exist_ok=True, parents=True)
    body = generate('valve_manifold', dict(size='03', length_mm=120, width_mm=100, height_mm=80))
    crossed = {**HOOKUP, '-Y': 'reservoir', '+Y': 'supply'}
    controls = {'case': requirements(), 'positive': measure(body, HOOKUP, DIAGRAM),
                'crossed': measure(body, crossed, DIAGRAM), 'missing': measure(body, HOOKUP, None)}
    for name, document in controls.items():
        (args.directory / f'{name}.json').write_text(json.dumps(document, indent=2) + '\n')


if __name__ == '__main__':
    main()
