"""Right-hand, single-start metric threads. All dimensions in mm, axis +Z."""

import math

from build123d import Axis, Helix, Polyline, Rot, Wire, make_face, revolve, sweep


def turned(*points):
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in points], close=True)), Axis.Z)


def groove(radius, pitch, bottom, top, internal):
    # ISO basic triangle H. External root flat P/4, crest P/8. Extend the
    # cutter past the stock without letting adjacent turns touch.
    h = math.sqrt(3) * pitch / 2
    if internal:
        root, edge = radius + 0.04 * pitch, radius - 0.66 * h
        flat, phase = 1 / 16, 0.5
    else:
        root, edge = radius - 5 * h / 8, radius + 0.04 * h
        flat, phase = 1 / 8, 0
    half = flat * pitch
    wide = half + abs(edge - root) / math.sqrt(3)
    z = bottom - pitch
    # Workaround: OCCT can silently miss the cylinder intersection on a
    # multi-turn spline surface. Keep each revolution a separate face.
    path = Wire([Helix(pitch, pitch, root, center=(0, 0, z + i * pitch))
                 for i in range(math.ceil((top - bottom) / pitch) + 2)])
    profile = make_face(Polyline((root, 0, z - half), (edge, 0, z - wide),
                                 (edge, 0, z + wide), (root, 0, z + half), close=True))
    return Rot(Z=360 * (z / pitch - phase)) * sweep(profile, path=path, is_frenet=True, clean=False)


def threaded_rod(d, pitch, bottom, top, tip_d=None, angle=45):
    r = d / 2
    tip = r - 0.65 * pitch if tip_d is None else tip_d / 2
    if not (0 < pitch < d / 2 and 0 < tip < r and 0 < angle < 90):
        raise ValueError("Invalid metric thread or tip chamfer")
    end = bottom + (r - tip) / math.tan(math.radians(angle))
    if end >= top:
        raise ValueError("Chamfer exceeds thread length")
    blank = turned((0, bottom), (tip, bottom), (r, end), (r, top), (0, top))
    return blank - groove(r, pitch, bottom, top, False)


def tap(d, pitch, bottom, top):
    """Through tap with 45 degree entries and an assumed 0.04P radial allowance."""
    if not 0 < pitch < d / 2 or top - bottom <= 1.25 * pitch:
        raise ValueError("Invalid metric tap size or depth")
    r = d / 2
    minor = r - 5 * math.sqrt(3) * pitch / 16 + 0.04 * pitch
    c = 0.625 * pitch
    bore = turned((0, bottom - c), (minor + 2 * c, bottom - c), (minor, bottom + c),
                  (minor, top - c), (minor + 2 * c, top + c), (0, top + c))
    return bore + groove(r, pitch, bottom, top, True)
