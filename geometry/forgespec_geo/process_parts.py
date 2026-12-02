"""Selected forming rules (vol. 1); dimensions in mm. No die-cast wall rule is inferred."""

from .mechanisms import DOWN, PX, UP, Frame
from . import library


def limits(kind):
    return library.get("Forming limits", kind)["limits"]


def radius(v):
    return (
        v["radius_mm"]
        if v.get("radius_mm") is not None
        else limits("bent_sheet")["bend"][v["bend_condition"]] * v["wall_mm"]
    )


def evaluated(kind, v):
    rule = limits(kind)
    l, w, h, t = (v[k] for k in ("length_mm", "width_mm", "height_mm", "wall_mm"))
    if kind == "cast_shell":
        r = v["radius_mm"]
        return [
            (
                "wall_min",
                max(l, w) <= rule["side_max"]
                and t >= rule["wall_min"]
                and min(l, w) > 2 * (t + r + h * rule["draft_run_per_rise"])
                and h > t,
                "1-2-5: sand mould aluminium <=200 x 200; minimum wall 3 mm",
            )
        ]
    if kind == "bent_sheet":
        r = radius(v)
        d, x = v["hole_diameter_mm"], v["hole_center_mm"]
        return [
            (
                "bend_radius_min",
                r >= rule["bend"][v["bend_condition"]] * t and min(l, h) > r + 2 * t,
                "1-3-14/15: inside radius by condition, flange height > r+2t",
            ),
            (
                "hole_edge_distance",
                min(l - x - d / 2, (w - d) / 2) >= max(rule["free_edge_t"] * t, rule["free_edge_min"])
                and x - r - t - d / 2 >= rule["bend_edge_t"] * t,
                "1-3-13/15: hole edge to free edge and bend centre",
            ),
        ]
    a, rh, d, od, bh = (v[k] for k in ("rib_mm", "rib_height_mm", "pilot_mm", "boss_od_mm", "boss_height_mm"))
    return [
        ("wall_uniform", min(w, l) > 2 * t and h > t, "Same wall on floor and four sides"),
        (
            "rib_ratio",
            abs(rule["wall_per_rib"] * a - t) < 1e-8 and rh <= rule["height_per_rib"] * a and rh <= h - t,
            "1-9-7: wall 2A, base A, height <=3A",
        ),
        (
            "boss_wall",
            rule["pilot_over"] < d <= rule["pilot_to"]
            and (od - d) / 2 >= rule["boss_wall_min"]
            and t >= rule["bottom_min"]
            and bh <= h - t
            and od < min(w, l) / 2 - 2 * t
            and bh <= rule["depth_per_d"] * d
            and bh <= rule["height_per_boss_wall"] * (od - d) / 2,
            "1-9-9: raised blind pilot, radial ligament, depth and bottom cover; screw engagement unverified",
        ),
    ]


def generate(kind, v):
    from build123d import Align, Box, Cylinder, Pos, RectangleRounded, Rot, loft

    l, w, h, t = (v[k] for k in ("length_mm", "width_mm", "height_mm", "wall_mm"))
    mn = (Align.MIN,) * 3
    if kind == "cast_shell":
        r = v["radius_mm"]

        def outline(z, offset):
            s = offset + (h - z) * limits(kind)["draft_run_per_rise"]
            return Pos(l / 2, w / 2, z) * RectangleRounded(l - 2 * s, w - 2 * s, r)

        return loft([outline(0, 0), outline(h, 0)]) - loft([outline(t, t), outline(h, t)])
    if kind == "bent_sheet":
        r = radius(v)
        R = r + t
        bend = Pos(R, w / 2, R) * Rot(90, 0, 0) * (Cylinder(R, w) - Cylinder(r, w))
        body = (
            (bend & Box(R, w, R, align=mn))
            + Pos(R, 0, 0) * Box(l - R, w, t, align=mn)
            + Pos(0, 0, R) * Box(t, w, h - R, align=mn)
        )
        return body - Pos(v["hole_center_mm"], w / 2, t / 2) * Cylinder(v["hole_diameter_mm"] / 2, t)
    shell = Box(l, w, h, align=mn) - Pos(t, t, t) * Box(l - 2 * t, w - 2 * t, h, align=mn)
    shell += Pos(t, (w - v["rib_mm"]) / 2, t) * Box(l - 2 * t, v["rib_mm"], v["rib_height_mm"], align=mn)
    for x in (l / 4, 3 * l / 4):
        for y in (w / 4, 3 * w / 4):
            bh = v["boss_height_mm"]
            shell += Pos(x, y, t + bh / 2) * (Cylinder(v["boss_od_mm"] / 2, bh) - Cylinder(v["pilot_mm"] / 2, bh))
    return shell


def specs(P, M):
    def make(kind):
        params = [P(k, k, required=True) for k in ("length_mm", "width_mm", "height_mm")]
        if kind == "cast_shell":
            params += [
                P("process", "Casting process", None, "str", required=True),
                P("wall_mm", "Wall", default=limits(kind)["wall_min"]),
                P("radius_mm", "Plan corner radius", required=True),
            ]
        elif kind == "bent_sheet":
            params += [
                P("wall_mm", "Sheet thickness", required=True),
                P("bend_condition", "Grade, condition and bend line relative to grain", None, "str", required=True),
                P("radius_mm", "Inside bend radius"),
                P("hole_diameter_mm", "Hole diameter", required=True),
                P("hole_center_mm", "Hole centre from outside upright face", required=True),
            ]
        else:
            params += [
                P(k, k, required=True)
                for k in ("wall_mm", "rib_mm", "rib_height_mm", "pilot_mm", "boss_od_mm", "boss_height_mm")
            ]

        def conflicts(v):
            if kind == "cast_shell" and v.get("process") not in (None, "sand_aluminium"):
                return [
                    (
                        "process",
                        "No verified pressure die-cast wall rule; change process only with approval",
                        [("Sand cast aluminium", "sand_aluminium", False)],
                    )
                ]
            if (
                kind == "bent_sheet"
                and v.get("bend_condition") is not None
                and v["bend_condition"] not in limits(kind)["bend"]
            ):
                return [
                    (
                        "bend_condition",
                        "Select a checked steel grade and condition",
                        [(k, k, False) for k in limits(kind)["bend"]],
                    )
                ]
            if any(v.get(p.name) is None for p in params if p.required or p.default is not None):
                return []
            keys = {
                "wall_min": "wall_mm",
                "draft_applied": "height_mm",
                "bend_radius_min": "radius_mm",
                "hole_edge_distance": "hole_center_mm",
                "wall_uniform": "wall_mm",
                "rib_ratio": "rib_mm",
                "boss_wall": "boss_od_mm",
            }
            return [(keys[n], msg, []) for n, ok, msg in evaluated(kind, v) if not ok]

        def frames(v):
            origin = (v["length_mm"] / 2, v["width_mm"] / 2, 0)
            out = {"floor": ("plane", [Frame(origin, DOWN, PX)])}
            if kind == "plastic_cover":
                out["pilots"] = (
                    "hole",
                    [
                        Frame((x * v["length_mm"], y * v["width_mm"], v["wall_mm"] + v["boss_height_mm"]), UP, PX)
                        for x in (0.25, 0.75)
                        for y in (0.25, 0.75)
                    ],
                )
            if kind == "bent_sheet":
                out["hole"] = ("hole", [Frame((v["hole_center_mm"], v["width_mm"] / 2, v["wall_mm"]), UP, PX)])
            return out

        return M(
            kind,
            params,
            frames,
            lambda v: generate(kind, v),
            lambda v: tuple(v[k] for k in ("length_mm", "width_mm", "height_mm")),
            "Floor datum; formed parts use table limits. Cast corners rounded in plan only. Plastic ribs omit root radius/draft; bosses have plain blind pilots.",
            conflicts=conflicts,
        )

    return {k: make(k) for k in ("cast_shell", "bent_sheet", "plastic_cover")}
