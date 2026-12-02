"""O-ring glands. The groove width and depth come from GB/T 3452.3 by O-ring section and service,
the groove diameter from the bore (piston: d3 = d4 - 2t) or rod (rod gland: d6 = d5 + 2t), and the
recommended O-ring from GB/T 3452.1.

Selection rule, labelled (engineering practice, not a table of the standard): a piston O-ring is the
largest standard d1 that the groove stretches by at least 1 %, a rod O-ring the smallest standard d1
not under the rod diameter. The seal check (checks.py) reports squeeze and stretch.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
SECTIONS = ("1.8", "2.65", "3.55", "5.3", "7")
SERVICES = ("hydraulic", "pneumatic", "static")
MIN_STRETCH = 0.01


def groove_row(v: Values) -> dict | None:
    return library.get("GB/T 3452.3", f"{float(v.get('o_ring_section_mm') or 0):g}")


def _rings(d2: float) -> list[dict]:
    return sorted((r for r in library.rows("GB/T 3452.1") if r["d2"] == d2 and r.get("status") != "unverified"), key=lambda r: r["d1"])


def gland(family: str, v: Values) -> dict:
    """Groove and O-ring for a piston or rod gland; raises when the section is not in the standard."""
    g = groove_row(v)
    if g is None:
        raise ValueError(f"GB/T 3452.3 has no O-ring section {v.get('o_ring_section_mm')}")
    service = v.get("service") or "hydraulic"
    side = "piston" if family == "o_ring_piston" else "rod"
    t = g[f"t_{side}_{service}"]
    b = g["b_pneumatic"] if service == "pneumatic" else g["b"]
    d2 = g["d2"]
    if side == "piston":
        d3 = float(v["bore_diameter_mm"]) - 2 * t
        ring = next((r for r in reversed(_rings(d2)) if r["d1"] * (1 + MIN_STRETCH) <= d3), None)
        groove_d = d3
    else:
        d5 = float(v["rod_diameter_mm"])
        ring = next((r for r in _rings(d2) if r["d1"] >= d5), None)
        groove_d = d5 + 2 * t
    return {"t": t, "b": b, "d2": d2, "groove_d": groove_d, "ring": ring, "Z": g["Z_min"]}


def _bore_conflicts(family: str):
    def conflicts(v: Values) -> list[tuple[str, str, list]]:
        if not v.get("o_ring_section_mm"):
            return []
        if groove_row(v) is None:
            return [("o_ring_section_mm", f"O 形圈截面 {v['o_ring_section_mm']} mm 不在 GB/T 3452.1 系列中",
                     [(f"{s} mm", s, i == 2) for i, s in enumerate(SECTIONS)])]
        key = "bore_diameter_mm" if family == "o_ring_piston" else "rod_diameter_mm"
        if not v.get(key):
            return []
        x = gland(family, v)
        if x["ring"] is None:
            return [("o_ring_section_mm", f"GB/T 3452.1 中没有截面 {x['d2']:g} mm 且能配这个沟槽的 O 形圈", [])]
        if family == "o_ring_piston" and x["groove_d"] < 0.5 * float(v["bore_diameter_mm"]):
            return [("o_ring_section_mm", "截面相对缸径过大，沟槽底径不到缸径的一半", [])]
        if family == "o_ring_rod_gland" and v.get("outer_diameter_mm") and float(v["outer_diameter_mm"]) <= x["groove_d"] + 2 * x["t"]:
            return [("outer_diameter_mm", f"外径至少要比沟槽底径 {x['groove_d']:g} mm 大两倍槽深", [])]
        return []
    return conflicts


def _looked_up(family: str):
    def looked_up(v: Values) -> list[tuple]:
        key = "bore_diameter_mm" if family == "o_ring_piston" else "rod_diameter_mm"
        if groove_row(v) is None or not v.get(key):
            return []
        x = gland(family, v)
        rule = f"GB/T 3452.3 d2 {x['d2']:g}, {v.get('service') or 'hydraulic'}"
        name = "d3" if family == "o_ring_piston" else "d6"
        out = [("groove_depth_mm", "沟槽深度 t", x["t"], "mm", rule), ("groove_width_mm", "沟槽宽度 b", x["b"], "mm", rule),
               ("groove_diameter_mm", f"沟槽底径 {name}", round(x["groove_d"], 3), "mm", f"{rule}: {name} = {'d4 - 2t' if name == 'd3' else 'd5 + 2t'}")]
        if x["ring"]:
            out.append(("o_ring", "配套 O 形圈", x["ring"]["designation"], None, "GB/T 3452.1, selection rule in seals.py"))
        return out
    return looked_up


def _length(v: Values) -> float:
    return float(v["length_mm"])


def frames(family: str):
    def f(v: Values):
        L = _length(v)
        return {
            # The groove sits mid-length: mate an O-ring's axis coaxial to "groove".
            "groove": ("axis", [Frame((0, 0, L / 2), UP, PX)]),
            "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, L), UP, PX)]),
        }
    return f


def piston_gen(v: Values):
    from build123d import Align, Cylinder, Pos

    x = gland("o_ring_piston", v)
    L, D = _length(v), float(v["bore_diameter_mm"])
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(D / 2, L, align=mn)
    body -= Pos(0, 0, (L - x["b"]) / 2) * (Cylinder(D / 2 + 1, x["b"], align=mn) - Cylinder(x["groove_d"] / 2, x["b"], align=mn))
    if v.get("rod_bore_mm"):
        body -= Cylinder(float(v["rod_bore_mm"]) / 2, L, align=mn)
    return body


def rod_gland_gen(v: Values):
    from build123d import Align, Cylinder, Pos

    x = gland("o_ring_rod_gland", v)
    L, d5 = _length(v), float(v["rod_diameter_mm"])
    D = float(v.get("outer_diameter_mm") or 0) or x["groove_d"] + 4 * x["t"] + 10
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(D / 2, L, align=mn) - Cylinder(d5 / 2, L, align=mn)
    return body - Pos(0, 0, (L - x["b"]) / 2) * Cylinder(x["groove_d"] / 2, x["b"], align=mn)


def piston_bbox(v: Values):
    D = float(v["bore_diameter_mm"])
    return D, D, _length(v)


def rod_gland_bbox(v: Values):
    x = gland("o_ring_rod_gland", v)
    D = float(v.get("outer_diameter_mm") or 0) or x["groove_d"] + 4 * x["t"] + 10
    return D, D, _length(v)


def section_options(v: Values) -> list[tuple[str, str, bool]]:
    return [(f"{s} mm", s, s == "3.55") for s in SECTIONS]


def specs(P, M) -> dict[str, Any]:
    common = [P("o_ring_section_mm", "O 形圈截面 d2", required=True, options=section_options),
              P("service", "工况", None, "str", default="hydraulic", choices=SERVICES), P("length_mm", "长度", required=True)]
    note = ("groove (axis at mid-length: mate a GB/T 3452.1 O-ring coaxial here), axis, top, bottom; groove width and depth "
            "from GB/T 3452.3, the matching O-ring is reported as the o_ring param")
    return {
        **cap_specs(P, M),
        "o_ring_piston": M("Piston with an O-ring groove (GB/T 3452.3)",
                           [P("bore_diameter_mm", "缸径 d4", required=True), *common, P("rod_bore_mm", "活塞杆孔径")],
                           frames("o_ring_piston"), piston_gen, piston_bbox, note,
                           conflicts=_bore_conflicts("o_ring_piston"), looked_up=_looked_up("o_ring_piston")),
        "o_ring_rod_gland": M("Rod gland with an internal O-ring groove (GB/T 3452.3)",
                              [P("rod_diameter_mm", "活塞杆直径 d5", required=True), *common, P("outer_diameter_mm", "外径")],
                              frames("o_ring_rod_gland"), rod_gland_gen, rod_gland_bbox, note,
                              conflicts=_bore_conflicts("o_ring_rod_gland"), looked_up=_looked_up("o_ring_rod_gland")),
    }


# ---- bearing end caps with a lip seal, felt ring or labyrinth ------------------------------------
#
# A through end cap (透盖) of a bearing housing: flange of diameter D2 bolted on the cap bolt circle D1
# with n1 bolts d4 (table 17-1-10, by the housing bore D), and a spigot of diameter D into the bore.
# z = 0 is the mounting face (flange underside), the flange runs to z = e and the spigot to z = -m; the
# shaft axis is Z. The seal sits in the cap bore: a GB/T 13871.1 lip seal in a seat D deep a_min from
# the outer face, a felt ring in a groove D0 x b (table 11-5-3), or JB/ZQ 4245 labyrinth grooves.
#
# Simplified, labelled (engineering practice, not from these tables): flange thickness e = 1.2 d4; the
# spigot is at least 5 mm long; the bore behind a lip seal is d + 2; the default housing bore is the
# smallest table D that leaves 5 mm of wall round the seal; a felt cap without a printed δmin (d 25..40)
# is b + 4 mm long; labyrinth grooves are semicircles of radius R (the 30° flanks and the oil return
# slot b are not drawn) and the felt ring itself is reported, not drawn.

LIP, FELT, LABYRINTH, CAP = "GB/T 13871.1", "Felt ring seal", "JB/ZQ 4245", "Bearing cap flange"
SEAL_TYPES = ("lip", "felt", "labyrinth")
CAP_MATERIALS = ("cast_iron", "steel")
FELT_FLANK = math.radians(7)  # half the 14° included flank angle of the felt groove


def _verified(standard: str) -> list[dict]:
    return [r for r in library.rows(standard) if r.get("status") != "unverified"]


def _num(v: Values, name: str) -> float | None:
    x = v.get(name)
    return float(x) if x not in (None, "") else None


def seal_type(v: Values) -> str:
    return str(v.get("seal_type") or "lip")


def lip_row(v: Values) -> dict | None:
    """The named GB/T 13871.1 seal, else the first unbracketed size for the shaft."""
    d = _num(v, "shaft_diameter_mm")
    if v.get("lip_seal"):
        r = library.get(LIP, str(v["lip_seal"]).lower().replace("×", "x").replace(" ", ""))
        return r if r and r.get("status") != "unverified" and r["d1"] == d else None
    rows = [r for r in _verified(LIP) if r["d1"] == d]
    return next((r for r in rows if not r["avoid"]), rows[0] if rows else None)


def felt_row(v: Values) -> dict | None:
    r = library.get(FELT, f"{_num(v, 'shaft_diameter_mm') or 0:g}")
    return r if r and r.get("status") != "unverified" else None


def labyrinth_row(v: Values) -> dict | None:
    d = _num(v, "shaft_diameter_mm") or 0
    for r in _verified(LABYRINTH):
        lo, hi = (r["d_min"], r["d_to"]) if r["d_min"] is not None else (r["d_over"], r["d_to"])
        if (d >= lo if r["d_min"] is not None else d > lo) and (hi is None or d <= hi):
            return r
    return None


def seal_row(v: Values) -> dict | None:
    return {"lip": lip_row, "felt": felt_row, "labyrinth": labyrinth_row}[seal_type(v)](v)


def _seat_od(v: Values, s: dict) -> float:
    """Largest diameter the seal cuts into the cap."""
    t = seal_type(v)
    if t == "lip":
        return s["D"]
    if t == "felt":
        return _num(v, "groove_outer_diameter_mm") or s["D0"]
    return _num(v, "shaft_diameter_mm") + 1 + 2 * (_num(v, "groove_radius_mm") or s["R"])


def cap_row(v: Values) -> dict | None:
    """Table 17-1-10 row for the housing bore: the stated one, else the smallest that leaves 5 mm of
    wall round the seal."""
    if v.get("housing_bore_mm"):
        r = library.get(CAP, f"{float(v['housing_bore_mm']):g}")
        return r if r and r.get("status") != "unverified" else None
    s = seal_row(v)
    if s is None:
        return None
    need = _seat_od(v, s) + 10
    return next((r for r in _verified(CAP) if r["D"] >= need), None)


def cap(v: Values) -> dict:
    """Every dimension of the cap: table values, overridden by stated ones where the family allows."""
    from . import standards as S

    s, c = seal_row(v), cap_row(v)
    if s is None or c is None:
        raise ValueError(f"no {seal_type(v)} seal end cap for a {v.get('shaft_diameter_mm')} mm shaft")
    d, t = float(v["shaft_diameter_mm"]), seal_type(v)
    bolt = str(v.get("bolt_size") or c["d4"])
    e = round(1.2 * S.thread(bolt)["d"], 1)
    x = {"seal": s, "cap": c, "d": d, "D": c["D"], "D1": c["D1"], "D2": c["D2"], "bolt": bolt,
         "n": int(v.get("bolt_count") or c["n1"]), "e": e}
    if t == "lip":
        x.update(seat_d=s["D"], seat_depth=_num(v, "seat_depth_mm") or s["a_min"], bore=d + 2)
        need = x["seat_depth"] + 3
    elif t == "felt":
        x.update(D0=_num(v, "groove_outer_diameter_mm") or s["D0"], d0=_num(v, "groove_bore_mm") or s["d0"],
                 b=_num(v, "groove_width_mm") or s["b"])
        x["bore"] = x["d0"]
        x["b_bore"] = x["b"] + (x["D0"] - x["d0"]) * math.tan(FELT_FLANK)
        delta = s["delta_cast_iron_min" if (v.get("cap_material") or "cast_iron") == "cast_iron" else "delta_steel_min"]
        x["delta_min"] = delta
        need = delta if delta else x["b"] + 4
    else:
        R, pitch = _num(v, "groove_radius_mm") or s["R"], _num(v, "groove_pitch_mm") or s["t"]
        n = int(v.get("groove_count") or s["n_usual"])
        x.update(R=R, t=pitch, grooves=n, bore=d + 1, a=n * pitch + R)
        need = x["a"] + 2
    x["m"] = max(5.0, round(need - e, 1))
    x["length"] = e + x["m"]
    return x


def _cap_holes(v: Values) -> dict:
    from .engine import HoleSet

    x = cap(v)
    pts = [((x["D1"] / 2 * math.cos(2 * math.pi * k / x["n"]), x["D1"] / 2 * math.sin(2 * math.pi * k / x["n"]), x["e"]), (0.0, 0.0, -1.0))
           for k in range(x["n"])]
    return {"bolt_holes": HoleSet(pts, x["e"], x["bolt"], "clearance")}


def cap_frames(v: Values):
    from .engine import hole_frames_of

    x = cap(v)
    out = {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
           "bottom": ("plane", [Frame((0, 0, -x["m"]), DOWN, PX)]), "top": ("plane", [Frame((0, 0, x["e"]), UP, PX)]),
           **hole_frames_of(_cap_holes(v))}
    if seal_type(v) == "lip":
        # A lip seal pressed to the floor of its seat: mate its axis coaxial here.
        out["seal_seat"] = ("axis", [Frame((0, 0, x["e"] - x["seat_depth"] + x["seal"]["b"] / 2), UP, PX)])
    return out


def cap_gen(v: Values):
    from build123d import Axis, Polyline, make_face, revolve

    from .engine import drill

    x = cap(v)
    e, m, top = x["e"], x["m"], x["e"]
    pts = [(x["D"] / 2, -m), (x["D"] / 2, 0.0), (x["D2"] / 2, 0.0), (x["D2"] / 2, e)]
    t = seal_type(v)
    if t == "lip":
        pts += [(x["seat_d"] / 2, top), (x["seat_d"] / 2, top - x["seat_depth"]), (x["bore"] / 2, top - x["seat_depth"])]
    elif t == "felt":
        zc, r0 = (e - m) / 2, x["d0"] / 2
        pts += [(r0, top), (r0, zc + x["b_bore"] / 2), (x["D0"] / 2, zc + x["b"] / 2), (x["D0"] / 2, zc - x["b"] / 2), (r0, zc - x["b_bore"] / 2)]
    else:
        r1, R, zm = x["bore"] / 2, x["R"], (e - m) / 2
        pts.append((r1, top))
        for k in range(x["grooves"]):
            zc = zm + ((x["grooves"] - 1) / 2 - k) * x["t"]
            pts += [(r1 + R * math.sin(a), zc + R * math.cos(a)) for a in (math.pi * i / 12 for i in range(13))]
    pts.append((x["bore"] / 2, -m))
    body = revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)
    return drill(body, _cap_holes(v)["bolt_holes"])


def cap_bbox(v: Values):
    x = cap(v)
    return x["D2"], x["D2"], x["length"]


def _nearest(values: list[float], want: float, n: int = 3) -> list[tuple[str, str, bool]]:
    vals = sorted(set(values), key=lambda d: (abs(d - want), d))[:n]
    return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(vals)]


def _cap_conflicts(v: Values) -> list[tuple[str, str, list]]:
    d, t = _num(v, "shaft_diameter_mm"), seal_type(v)
    if not d:
        return []
    if t == "lip" and lip_row(v) is None:
        same = [r for r in _verified(LIP) if r["d1"] == d]
        if v.get("lip_seal") and same:
            return [("lip_seal", f"{LIP} 中没有配 {d:g} mm 轴的油封 {v['lip_seal']}",
                     [(r["designation"], r["designation"], i == 0) for i, r in enumerate(same)])]
        return [("shaft_diameter_mm", f"{LIP} 没有内径 {d:g} mm 的旋转轴唇形密封圈，需取标准轴径", _nearest([r["d1"] for r in _verified(LIP)], d))]
    if t == "felt" and felt_row(v) is None:
        return [("shaft_diameter_mm", f"毡圈油封表 11-5-3 没有 {d:g} mm 轴径", _nearest([r["d"] for r in _verified(FELT)], d))]
    if t == "labyrinth" and labyrinth_row(v) is None:
        return [("shaft_diameter_mm", f"{LABYRINTH} 迷宫密封槽适用于轴径 25 mm 以上", [("25 mm", "25", True)])]
    s = seal_row(v)
    need = _seat_od(v, s) + 10
    bores = [r["D"] for r in _verified(CAP) if r["D"] >= need]
    if v.get("housing_bore_mm"):
        D = float(v["housing_bore_mm"])
        if cap_row(v) is None:
            return [("housing_bore_mm", f"轴承座凸缘表 17-1-10 没有 {D:g} mm 的座孔", _nearest(bores or [r["D"] for r in _verified(CAP)], D))]
        if D < need:
            return [("housing_bore_mm", f"座孔 {D:g} mm 装不下密封（需不小于 {need:g} mm，留 5 mm 壁厚）", _nearest(bores, need))]
    elif not bores:
        return [("shaft_diameter_mm", f"轴承座凸缘表 17-1-10 最大座孔 200 mm，放不下 {d:g} mm 轴的密封", [])]
    if t == "labyrinth" and v.get("groove_count") and not 2 <= int(v["groove_count"]) <= 4:
        return [("groove_count", f"{LABYRINTH} 槽数一般 2~4", [("3", "3", True), ("2", "2", False), ("4", "4", False)])]
    return []


def cap_looked_up(v: Values) -> list[tuple]:
    if not v.get("shaft_diameter_mm") or seal_row(v) is None or cap_row(v) is None:
        return []
    x, t, s = cap(v), seal_type(v), seal_row(v)
    rule = f"table 17-1-10, D {x['D']:g}"
    out = [("housing_bore_mm", "轴承座孔径 D", x["D"], "mm", rule + ("" if v.get("housing_bore_mm") else " (smallest with 5 mm wall round the seal)")),
           ("bolt_circle_mm", "螺栓分布圆 D1", x["D1"], "mm", rule), ("flange_diameter_mm", "端盖凸缘直径 D2", x["D2"], "mm", rule),
           ("bolt_size", "端盖螺栓 d4", x["cap"]["d4"], None, rule), ("bolt_count", "螺栓数 n1", x["cap"]["n1"], None, rule),
           ("flange_thickness_mm", "凸缘厚 e", x["e"], "mm", "e = 1.2 d4 (engineering practice, simplified)"),
           ("cap_length_mm", "端盖总长", x["length"], "mm", "seal length plus floor, spigot at least 5 mm (simplified)")]
    if t == "lip":
        r = f"{LIP} {s['designation']}"
        out += [("lip_seal", "油封", s["designation"], None, r + ("" if v.get("lip_seal") else " (first unbracketed size for the shaft)")),
                ("seat_diameter_mm", "油封座孔 D", s["D"], "mm", r), ("seat_depth_mm", "座孔深 a", s["a_min"], "mm", r + " a_min"),
                ("seal_width_mm", "油封宽 b", s["b"], "mm", r), ("lead_in_mm", "轴导入倒角 d1-d2", s["lead_in_max"], "mm", r)]
    elif t == "felt":
        r = f"table 11-5-3, d {s['d']:g}"
        out += [("felt_ring", "毡圈", f"毡圈 {s['d']:g}", None, r), ("felt_outer_diameter_mm", "毡圈外径 D", s["D"], "mm", r),
                ("felt_bore_mm", "毡圈内径 d1", s["d1"], "mm", r), ("felt_width_mm", "毡圈宽 B", s["B"], "mm", r),
                ("groove_outer_diameter_mm", "槽径 D0", s["D0"], "mm", r), ("groove_bore_mm", "端盖孔 d0", s["d0"], "mm", r),
                ("groove_width_mm", "槽宽 b", s["b"], "mm", r)]
        if x["delta_min"]:
            out.append(("wall_min_mm", "槽处最小壁厚 δ", x["delta_min"], "mm", f"{r}, {v.get('cap_material') or 'cast_iron'} cap"))
    else:
        r = f"{LABYRINTH} d {s['designation']}"
        out += [("groove_radius_mm", "槽半径 R", s["R"], "mm", r), ("groove_pitch_mm", "槽距 t", s["t"], "mm", r),
                ("groove_count", "槽数 n", s["n_usual"], None, r + " (usual 3)"), ("bore_diameter_mm", "端盖孔 d1", x["d"] + 1, "mm", r + ": d1 = d + 1"),
                ("labyrinth_length_mm", "迷宫段长 a", x["a"], "mm", r + ": a = nt + R"), ("oil_slot_width_mm", "回油槽宽 b", s["b"], "mm", r)]
    return out


def cap_problems(v: Values) -> tuple[str, list[str], str]:
    """(check name, problems, summary) of a cap's seal seat or grooves against its table."""
    x, t, s = cap(v), seal_type(v), seal_row(v)
    p = []
    if t == "lip":
        if x["seat_d"] != s["D"]:
            p.append(f"seat Ø{x['seat_d']:g} != seal D {s['D']:g}")
        if x["seat_depth"] < s["a_min"]:
            p.append(f"seat depth {x['seat_depth']:g} < a_min {s['a_min']:g} ({LIP} {s['designation']})")
        return "seal_from_standard", p, f"{LIP} {s['designation']}: seat Ø{x['seat_d']:g} x {x['seat_depth']:g} deep (a_min {s['a_min']:g})"
    if t == "felt":
        for name, key in (("D0", "D0"), ("d0", "d0"), ("b", "b")):
            if x[key] != s[key]:
                p.append(f"groove {name} {x[key]:g} != {s[key]:g} (table 11-5-3)")
        if x["delta_min"] and x["length"] < x["delta_min"]:
            p.append(f"cap {x['length']:g} mm long at the groove < δmin {x['delta_min']:g}")
        return "groove_from_standard", p, f"felt groove D0 {x['D0']:g}, d0 {x['d0']:g}, b {x['b']:g} for d {x['d']:g} (table 11-5-3), cap {x['length']:g} mm"
    for name in ("R", "t"):
        if x[name] != s[name]:
            p.append(f"groove {name} {x[name]:g} != {s[name]:g} ({LABYRINTH})")
    if not 2 <= x["grooves"] <= 4:
        p.append(f"{x['grooves']} grooves, {LABYRINTH} gives 2 to 4")
    return "groove_from_standard", p, f"{x['grooves']} labyrinth grooves R {x['R']:g} at t {x['t']:g}, bore d + 1 = {x['bore']:g}, a = nt + R = {x['a']:g} ({LABYRINTH})"


def cap_specs(P, M) -> dict[str, Any]:
    return {"seal_end_cap": M("Bearing through end cap with a lip seal, felt ring or labyrinth (GB/T 13871.1, table 11-5-3, JB/ZQ 4245, table 17-1-10)", [
        P("shaft_diameter_mm", "轴径 d", required=True), P("seal_type", "密封型式", None, "str", default="lip", choices=SEAL_TYPES),
        P("lip_seal", "油封规格 d1×D×b", None, "str"), P("housing_bore_mm", "轴承座孔径 D（轴承外径）"),
        P("bolt_size", "端盖螺栓", None, "str"), P("bolt_count", "端盖螺栓数", None, "int"),
        P("cap_material", "端盖材料", None, "str", default="cast_iron", choices=CAP_MATERIALS), P("groove_count", "迷宫槽数", None, "int"),
        P("seat_depth_mm", "油封座孔深"), P("groove_outer_diameter_mm", "毡圈槽径 D0"), P("groove_bore_mm", "毡圈端盖孔 d0"),
        P("groove_width_mm", "毡圈槽宽 b"), P("groove_radius_mm", "迷宫槽半径 R"), P("groove_pitch_mm", "迷宫槽距 t")],
        cap_frames, cap_gen, cap_bbox,
        "axis (shaft axis Z: mate a shaft coaxial), mount (z = 0, flange underside: coincident to the housing face; the spigot of "
        "diameter housing_bore_mm goes into the bore toward -Z), top (outer face), bolt_holes (n1 clearance holes on D1 for bolts of "
        "bolt_size), seal_seat (lip seals only: mate the GB/T 13871.1 seal's axis coaxial here); housing bore, bolt circle and bolts "
        "from table 17-1-10, the seal seat or grooves from GB/T 13871.1, table 11-5-3 or JB/ZQ 4245",
        holes=_cap_holes, hole_names=("bolt_holes",), conflicts=_cap_conflicts, looked_up=cap_looked_up)}
