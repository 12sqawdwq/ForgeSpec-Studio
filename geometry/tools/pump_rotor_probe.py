"""Bound free rotation in the exported A-gear-pump fixture with the drive gear held still."""

import argparse
import json
from math import cos, degrees, radians
from pathlib import Path

from build123d import GeomType, import_step


def probe(step, normal_travel_mm):
    if normal_travel_mm <= 0:
        raise ValueError("normal travel must be positive")
    parts = import_step(step).children
    shaft, = [p for p in parts if p.label.startswith("Idler_shaft__")]
    axis = next(f.axis_of_rotation for f in shaft.faces() if f.geom_type == GeomType.CYLINDER)
    gears = [p for p in parts if p.label.startswith("Pump_gear__")]
    driven, fixed = sorted(gears, key=lambda p: (p.center() - axis.position).cross(axis.direction).length)
    # Module 3, 12 teeth (brief), 20-degree pressure angle (fixture's spur family).
    half_angle = degrees(normal_travel_mm / (2 * 18 * cos(radians(20))))
    overlap = []
    for angle in (-half_angle, 0, half_angle):
        common = fixed.intersect(driven.rotate(axis, angle))
        overlap.append(sum(s.volume for s in common or []))
    return {"normalTravelMm": normal_travel_mm, "halfAngleDeg": half_angle,
            "overlapMm3MinusZeroPlus": overlap,
            "travelExcluded": overlap[1] == 0 and min(overlap[0], overlap[2]) > 1e-6}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", type=Path)
    parser.add_argument("normal_travel_mm", type=float)
    args = parser.parse_args()
    print(json.dumps(probe(args.step, args.normal_travel_mm), indent=2))
