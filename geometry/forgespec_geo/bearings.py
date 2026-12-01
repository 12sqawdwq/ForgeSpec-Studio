"""Rolling bearing solids: inner ring, outer ring and rolling elements inside the standard envelope
(d, D and width from the standard table). Simplified, labelled: the tables give the envelope and,
for some series, the ball or roller set diameter (Dw, Fw, Ew); where they do not, the element size
(0.3 (D - d)) and count (elements spaced 1.25 element diameters on the pitch circle) are
illustrative, cages and seals are not modelled, and spherical rollers are drawn as barrels of
cylinders. Every solid stays within d..D and the width, so fits and interference checks see the
same envelope as before.
"""

from __future__ import annotations

import math
from typing import Any

STYLE = {
    "ISO 15": "ball", "GB/T 292": "ball", "GB/T 281": "ball2",
    "GB/T 283": "cylindrical", "GB/T 288": "spherical",
    "GB/T 297": "tapered", "GB/T 299": "tapered2", "GB/T 300": "tapered4",
    "GB/T 301": "thrust",
}


def _ring(r_out: float, r_in: float, h: float, z: float = 0.0):
    from build123d import Align, Cylinder, Pos

    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    return Pos(0, 0, z) * (Cylinder(r_out, h, align=mn) - Cylinder(r_in, h, align=mn))


def _count(pitch_r: float, dw: float) -> int:
    return max(6, int(2 * math.pi * pitch_r / (1.25 * dw)))


def _around(make, n: int, r: float):
    from build123d import Pos, Rot

    out = None
    for k in range(n):
        a = 360 * k / n
        s = Rot(0, 0, a) * Pos(r, 0, 0) * make()
        out = s if out is None else out + s
    return out


def bearing_shape(std: str, v: dict[str, Any]):
    from build123d import Align, Cone, Cylinder, Pos, Sphere

    d, D = float(v["inner_diameter_mm"]), float(v["outer_diameter_mm"])
    w = float(v["width_mm"])
    style = STYLE[std]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    t = 0.18 * (D - d) / 2  # ring wall
    if style == "thrust":
        dw = min(0.42 * w, 0.8 * (D - d) / 2)
        washer = (w - dw) / 2 + 0.15 * dw
        rm = (D + d) / 4
        body = _ring(D / 2, d / 2 + 0.2, washer) + _ring(D / 2 - 0.2, d / 2, washer, w - washer)
        balls = _around(lambda: Pos(0, 0, w / 2) * Sphere(dw / 2), _count(rm, dw), rm)
        return body + balls
    ri, ro = d / 2 + t, D / 2 - t  # raceway radii
    gap = ro - ri
    rm = (ri + ro) / 2
    if style in ("ball", "ball2"):
        dw = float(v.get("ball_diameter_mm") or 0) or min(1.15 * gap, 0.9 * w)
        body = _ring(ri + 0.2 * dw, d / 2, w) + _ring(D / 2, ro - 0.2 * dw, w)
        rows = [w / 2] if style == "ball" else [w / 4, 3 * w / 4]
        if style == "ball2":
            dw = min(dw, 0.45 * w)
        n = _count(rm, dw)
        for z in rows:
            body += _around(lambda z=z: Pos(0, 0, z) * Sphere(dw / 2), n, rm)
        return body
    if style in ("cylindrical", "spherical"):
        fw = float(v.get("roller_set_bore_mm") or 0)
        ew = float(v.get("roller_set_outer_mm") or 0)
        if fw:
            ri = fw / 2
        if ew:
            ro = ew / 2
        dw = ro - ri
        rm = (ri + ro) / 2
        lw = 0.7 * w
        body = _ring(ri, d / 2, w) + _ring(D / 2, ro, w)
        # lips on the ring that guides the rollers
        body += _ring(ri + 0.3 * dw, d / 2, 0.1 * w) + _ring(ri + 0.3 * dw, d / 2, 0.1 * w, 0.9 * w) if not ew else \
            _ring(D / 2, ro - 0.3 * dw, 0.1 * w) + _ring(D / 2, ro - 0.3 * dw, 0.1 * w, 0.9 * w)
        if style == "cylindrical":
            body += _around(lambda: Pos(0, 0, (w - lw) / 2) * Cylinder(0.49 * dw, lw, align=mn), _count(rm, dw), rm)
        else:
            lw = 0.38 * w
            for z in ((w / 2 - lw) / 2 + 0.02 * w, w / 2 + (w / 2 - lw) / 2 - 0.02 * w):
                body += _around(lambda z=z: Pos(0, 0, z) * Cylinder(0.47 * dw, lw, align=mn), _count(rm, dw), rm)
        return body
    # tapered: rows of cone rollers between a cone (inner) and cup (outer)
    rows = {"tapered": 1, "tapered2": 2, "tapered4": 4}[style]
    rw = w / rows
    body = _ring(ri, d / 2, w) + _ring(D / 2, ro, w)
    dw = gap
    n = _count(rm, dw)
    lw = 0.78 * rw
    for k in range(rows):
        z0 = k * rw + (rw - lw) / 2
        flip = k % 2 == 1
        big, small = 0.5 * dw, 0.36 * dw
        r1, r2 = (small, big) if flip else (big, small)
        body += _around(lambda z0=z0, r1=r1, r2=r2: Pos(0, 0, z0) * Cone(r1, r2, lw, align=mn), n, rm)
    return body
