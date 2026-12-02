"""Measure the cold P17 spur fixture's exported STEP. No design parameters, mate frames or scoring."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from build123d import Axis, CenterOf, GeomType, import_step


def cylinders(shape):
    return [f for f in shape.faces() if f.geom_type == GeomType.CYLINDER]


def crossings(shape, x, z):
    return sorted(
        pt.Y for pt, _ in shape.find_intersection_points(Axis((x, -200, z), (0, 1, 0)))
    )


def clamp_path(bolt, base, lid):
    # Follow the screw's own shank axis, not the six requested coordinates or mate count.
    shank = min(cylinders(bolt), key=lambda f: f.radius)
    axis = shank.axis_of_rotation
    if abs(axis.direction.Z) < 0.999999:
        return None
    x, y, _ = axis.position

    def hole(part, r):
        return any(
            abs(f.radius - r) < 0.001
            and f.axis_of_rotation.is_parallel(axis, 1e-5)
            and (f.axis_of_rotation.position - axis.position)
            .cross(axis.direction)
            .length
            < 0.001
            for f in cylinders(part)
        )

    # A section through the head bearing annulus crosses head, lid, and base. The shank must
    # also extend into the receiving bore without bottoming; no inference about actual preload.
    def seated(dx, dy):
        return all(
            part.is_inside((x + r * dx, y + r * dy, z))
            for part, r, z in (
                (bolt, 8, 15.1),
                (lid, 8, 14.9),
                (lid, 8, 0.1),
                (base, 8, -0.1),
                (base, 6, -20.1),
            )
        )

    if (
        hole(lid, 6.75)
        and hole(base, 5.125)
        and any(seated(dx, dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        and bolt.is_inside((x + 4, y, -19.9))
        and not base.is_inside((x, y, -20.1))
    ):
        return (round(x, 3), round(y, 3))
    return None


def keyed_hub(shaft, gear, keys, shaft_axis):
    # Probe a loaded flank across the shaft/hub boundary (nominal 10 mm key). A loose key
    # merely present on the exposed shaft extension must not complete a hub torque path.
    for key in keys:
        c = key.center(CenterOf.MASS)
        o = shaft_axis.position + shaft_axis.direction * (c - shaft_axis.position).dot(
            shaft_axis.direction
        )
        radial = (c - o).normalized()
        side = radial.cross(shaft_axis.direction)
        if all(
            key.is_inside(o + radial * r + side * 4.9)
            and part.is_inside(o + radial * r + side * 5.1)
            for r, part in ((16.5, shaft), (18.5, gear))
        ):
            return True
    return False


def measure(step):
    by = defaultdict(list)
    for part in import_step(step).children:
        by[part.label].append(part)
    evidence = []
    source = "STEP " + hashlib.sha256(Path(step).read_bytes()).hexdigest()

    def record(name, value, unit, method):
        evidence.append(
            {
                "requirementId": name,
                "observed": round(value, 7),
                "unit": unit,
                "source": source + "; " + method,
            }
        )

    base, lid = by["base__p17_split_case_"], by["lid__p17_split_case_"]
    bolts = by["ISO_4762_M12x35"]
    if len(base) == len(lid) == 1:
        paths = {p for b in bolts if (p := clamp_path(b, base[0], lid[0])) is not None}
        record(
            "clamp-paths",
            len(paths),
            "paths",
            "distinct shanks, coaxial lid/base bores, seated heads, clamp contact and engaged tips",
        )

    shafts, gears, axes, counts = [], [], [], []
    for name in ("pinion", "wheel"):
        ss, gs = by[name + "_shaft__p17_keyed_shaft_"], by[name + "__spur_gear_"]
        if len(ss) != 1 or len(gs) != 1:
            continue
        shafts.append(ss[0])
        gears.append(gs[0])
        axes.append(max(cylinders(ss[0]), key=lambda f: f.area).axis_of_rotation)
        tips = cylinders(gs[0])
        outer = max(f.radius for f in tips)
        counts.append(sum(abs(f.radius - outer) < 1e-4 for f in tips))
    if len(axes) == 2:
        record(
            "axis-angle",
            math.degrees(
                math.acos(min(1, abs(axes[0].direction.dot(axes[1].direction))))
            ),
            "deg",
            "journal cylinder axes",
        )
        record(
            "centres",
            (axes[1].position - axes[0].position).cross(axes[0].direction).length,
            "mm",
            "journal spacing transverse to input axis",
        )
        record(
            "keyed-hubs",
            sum(
                keyed_hub(s, g, by[n + "_keys__p17_key_"], a)
                for s, g, n, a in zip(shafts, gears, ("pinion", "wheel"), axes)
            ),
            "joints",
            "loaded-flank solid probes inside/outside the key at both shaft and gear material",
        )
        if all(abs(a.direction.Y) > 0.999999 for a in axes):
            spans = [g.bounding_box() for g in gears]
            record(
                "face-overlap",
                max(0, min(b.max.Y for b in spans) - max(b.min.Y for b in spans)),
                "mm",
                "intersection length of built gear face intervals along Y",
            )
            record(
                "ideal-ratio",
                -counts[0] / counts[1],
                "rev/rev",
                f"external pair tip-land counts {counts[0]}/{counts[1]}; both rotations right-handed about +Y; ideal only",
            )

    rings = by["ISO_15_6207"]
    stops = base + lid + by["caps__seal_end_cap_"] + by["Outer_race_packing__spacer_"]
    # A line at the outer race radius intersects real shoulder, packing and pilot faces. The
    # first obstruction, not necessarily the named end cap, determines available travel.
    for name, x in [("input", 0), ("output", 125)]:
        for end, sign in [("fixed", -1), ("float", 1)]:
            rows = []
            for z in (-34, 34):
                ring_hits = [
                    p for r in rings for p in crossings(r, x, z) if p * sign > 0
                ]
                if len(ring_hits) != 2:
                    break
                lo, hi = sorted(p * sign for p in ring_hits)
                faces = [p * sign for s in stops for p in crossings(s, x, z)]
                inside = [p for p in faces if p <= lo + 1e-5]
                outside = [p for p in faces if p >= hi - 1e-5]
                if inside and outside:
                    rows.append((max(inside), min(outside), hi - lo))
            if len(rows) != 2:
                continue
            a, b, w = (
                max(r[0] for r in rows),
                min(r[1] for r in rows),
                max(r[2] for r in rows),
            )
            record(
                f"{name}-{end}-travel",
                b - a - w,
                "mm",
                "first outward stop minus inboard shoulder minus outer-race width, measured at Z=±34",
            )
            if (name, end) == ("input", "float"):
                for suffix, value in [("stop", b), ("shoulder", -a), ("width", -w)]:
                    record(
                        "chain-" + suffix,
                        value,
                        "mm",
                        "signed input +Y axial chain; radial sections at Z=±34",
                    )
    return {"caseId": "P17-one-stage-reducer", "evidence": evidence}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.step), indent=2))
