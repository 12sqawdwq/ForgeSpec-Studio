"""Inspect the exported STEP in assembly coordinates, without generator parameters."""

import json
import sys

from build123d import GeomType, import_step


def inspect(case, shape):
    if case == 'M1':
        holes = [f for f in shape.faces() if f.geom_type == GeomType.CYLINDER and abs(f.axis_of_rotation.direction.Z) > 0.9999]
        return {'verticalBores': sorted([f.axis_of_rotation.position.X, 2 * f.radius, f.bounding_box().size.Z] for f in holes)}
    if case == 'M2':
        profiles = []
        for solid in sorted(shape.solids(), key=lambda s: s.bounding_box().size.Z, reverse=True):
            # End arcs at the top of a tooth span its width. Root arcs have the smaller radius.
            top = solid.bounding_box().max.Z
            arcs = [e for e in solid.edges() if e.geom_type == GeomType.CIRCLE and abs(e.bounding_box().min.Z - top) < 1e-5 and len(e.vertices()) == 2]
            major = max(e.radius for e in arcs)
            profiles.append({'minor': 2 * min(e.radius for e in arcs), 'major': 2 * major,
                             'widths': [round((e.vertices()[0].center() - e.vertices()[1].center()).length, 5) for e in arcs if abs(e.radius - major) < 1e-5]})
        return {'profiles': profiles}
    rail, carriage = sorted(shape.solids(), key=lambda s: s.bounding_box().size.Y, reverse=True)
    return {'offsetMm': carriage.bounding_box().center().Y - rail.bounding_box().center().Y}


print(json.dumps(inspect(sys.argv[1], import_step(sys.argv[2]))))
