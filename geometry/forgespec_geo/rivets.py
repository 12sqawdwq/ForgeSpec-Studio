"""Riveted lap joints. Every table dimension comes from the standards library: GB/T 12618.1 open end
blind rivets (table 6-2-16), GB/T 867 half round head rivets (table 6-2-12), GB/T 152.1 rivet holes
(table 6-2-4) and pitch and edge distances (table 6-2-2 with its note 3 for non-ferrous metals), and the
solid rivet length formulas of table 6-2-3.

Layouts: a lap's z = 0 is the underside of the lower sheet; the upper sheet lies on it, the load runs
along X and the single rivet row along Y at x = 0, its holes entering from the top face. The upper sheet
ends at x = +e1 and runs to -X, the lower sheet starts at x = -e1 and runs to +X, so the overlap is 2 e1. A rivet's z = 0 is the head seat on the upper
sheet, +Z out of the joint.

Simplified, labelled: rivets are drawn before setting (body length l below the head; the blind head a
blind rivet forms and the closing head of a solid rivet are not drawn, nor the blind rivet's mandrel);
both heads are spherical caps through dk and k.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
BLIND, SOLID, HOLES, SPACING = "GB/T 12618.1", "GB/T 867", "GB/T 152.1", "Rivet spacing"
TYPES = ("blind", "solid")
MATERIALS = ("aluminum", "steel")


def _ok(standard: str, key: Any) -> dict | None:
    r = library.get(standard, key)
    return r if r and r.get("status") != "unverified" else None


def _d(v: Values, name: str) -> str:
    x = v.get(name)
    return f"{float(x):g}" if x not in (None, "") else ""


def rivet_type(v: Values) -> str:
    return str(v.get("rivet_type") or "blind")


def _rule(name: str) -> dict:
    return library.get(SPACING, name)


def rivet_hole(rivet_type: str, d: str) -> tuple[float, dict] | None:
    """Hole diameter d0 and the rivet row: a blind rivet's own hole (table 6-2-16, drawn at its max), a
    solid rivet's GB/T 152.1 fine assembly hole (table 6-2-4)."""
    if rivet_type == "blind":
        r = _ok(BLIND, d)
        return (r["hole_max"], r) if r else None
    r, h = _ok(SOLID, d), _ok(HOLES, d)
    return (h["d0_fine"], r) if r and h and h.get("d0_fine") else None


def _options(rivet_type: str, want: float) -> list[tuple[str, str, bool]]:
    rows = [r for r in library.rows(BLIND if rivet_type == "blind" else SOLID) if rivet_hole(rivet_type, r["designation"])]
    rows.sort(key=lambda r: abs(r["d"] - want))
    return [(f"Φ{r['designation']}", r["designation"], i == 0) for i, r in enumerate(rows[:3])]


# ---- lap joint ----------------------------------------------------------------------------------

def _sheets(v: Values) -> tuple[float, float]:
    t1 = float(v["sheet_thickness_mm"])
    return t1, float(v.get("second_sheet_thickness_mm") or t1)


def limits(v: Values) -> dict[str, tuple[float, float, str]] | None:
    """Allowed [min, max] of pitch t, edge e1 (along the load) and e2 (across it, sheared edge) for the
    lap: GB/T 152.1 table 6-2-2 for steel in multiples of d0, the maximum the smaller of the d0 and δ
    multiples (δ the thinner sheet; one row is an outer row, chain rows). Non-ferrous sheets take note 3's
    minima in multiples of d (t >= 2.5d, e1 >= d, e2 >= 1.8d); note 3 states no maxima, so the table's
    maxima apply (simplified, labelled)."""
    hole = rivet_hole(rivet_type(v), _d(v, "rivet_diameter_mm"))
    if hole is None or v.get("sheet_thickness_mm") is None:
        return None
    d0, d, delta = hole[0], float(v["rivet_diameter_mm"]), min(_sheets(v))
    mx = lambda r: min(r["max_d0"] * d0, r["max_delta"] * delta)  # noqa: E731 - local formula
    pitch, e1, e2 = _rule("pitch_outer"), _rule("edge_e1"), _rule("edge_e2_sheared")
    if str(v.get("sheet_material") or "aluminum") == "steel":
        return {"pitch": (pitch["min_chain"] * d0, mx(pitch), f"{pitch['min_chain']:g}d0 .. min({pitch['max_d0']:g}d0, {pitch['max_delta']:g}δ)"),
                "e1": (e1["min_chain"] * d0, mx(e1), f"{e1['min_chain']:g}d0 .. min({e1['max_d0']:g}d0, {e1['max_delta']:g}δ)"),
                "e2": (e2["min_chain"] * d0, mx(e2), f"{e2['min_chain']:g}d0 .. min({e2['max_d0']:g}d0, {e2['max_delta']:g}δ)")}
    np_, n1, n2 = _rule("nonferrous_pitch"), _rule("nonferrous_edge_e1"), _rule("nonferrous_edge_e2")
    return {"pitch": (np_["min_chain"] * d, mx(pitch), f"{np_['min_chain']:g}d (note 3) .. min({pitch['max_d0']:g}d0, {pitch['max_delta']:g}δ)"),
            "e1": (n1["min_chain"] * d, mx(e1), f"{n1['min_chain']:g}d (note 3) .. min({e1['max_d0']:g}d0, {e1['max_delta']:g}δ)"),
            "e2": (n2["min_chain"] * d, mx(e2), f"{n2['min_chain']:g}d (note 3) .. min({e2['max_d0']:g}d0, {e2['max_delta']:g}δ)")}


def _e2(v: Values) -> float:
    return float(v.get("side_edge_mm") or v["edge_distance_mm"])


PARAM = {"pitch": ("pitch_mm", "间距 t"), "e1": ("edge_distance_mm", "边距 e1（平行于载荷）"), "e2": ("side_edge_mm", "边距 e2（垂直于载荷）")}


def lap_problems(v: Values) -> list[str]:
    """Self-checks of the row layout against GB/T 152.1: pitch t, e1 and e2 within the allowed range."""
    lim = limits(v)
    if lim is None:
        return ["no rivet of this type and diameter in the tables"]
    have = {"pitch": float(v["pitch_mm"]), "e1": float(v["edge_distance_mm"]), "e2": _e2(v)}
    return [f"{PARAM[k][0]} {have[k]:g} outside {lo:.2f}..{hi:.2f} ({rule}, GB/T 152.1 table 6-2-2)"
            for k, (lo, hi, rule) in lim.items() if not lo - 1e-9 <= have[k] <= hi + 1e-9]


def _lap_conflicts(v: Values) -> list[tuple[str, str, list]]:
    d = _d(v, "rivet_diameter_mm")
    if not d:
        return []
    if rivet_hole(rivet_type(v), d) is None:
        std = BLIND if rivet_type(v) == "blind" else f"{SOLID} / {HOLES}"
        return [("rivet_diameter_mm", f"{std} 没有 Φ{d} 的{'抽芯' if rivet_type(v) == 'blind' else '实心'}铆钉（或无钉孔直径），需取标准规格", _options(rivet_type(v), float(d)))]
    lim = limits(v)
    if lim is None or any(v.get(p) is None for p in ("pitch_mm", "edge_distance_mm")):
        return []
    out = []
    have = {"pitch": float(v["pitch_mm"]), "e1": float(v["edge_distance_mm"]), "e2": _e2(v)}
    for k, (lo, hi, rule) in lim.items():
        if lo - 1e-9 <= have[k] <= hi + 1e-9:
            continue
        name, label = PARAM["e1"] if k == "e2" and not v.get("side_edge_mm") else PARAM[k]
        if k == "e2" and name == "edge_distance_mm":
            label += "（e2 默认同 e1）"
        lo_r, hi_r = math.ceil(lo * 2 - 1e-9) / 2, math.floor(hi * 2 + 1e-9) / 2
        opts = [(f"{x:g} mm", f"{x:g}", i == 0) for i, x in enumerate(dict.fromkeys([lo_r, round((lo_r + hi_r) / 2), hi_r])) if lo_r <= x <= hi_r]
        if any(o[0] == name for o in out):
            continue
        out.append((name, f"{label} {have[k]:g} mm 超出允许范围 {lo:.2f}~{hi:.2f} mm（{rule}，GB/T 152.1 表 6-2-2）", opts))
    return out


def _range_options(v: Values, key: str) -> list[tuple[str, str, bool]]:
    lim = limits(v)
    if lim is None:
        return []
    lo, hi, _ = lim[key]
    x = math.ceil(lo)
    return [(f"{y:g} mm", f"{y:g}", i == 0) for i, y in enumerate(sorted({x, x + 2, math.floor(hi)})) if lo <= y <= hi]


def lap_dims(v: Values) -> dict:
    hole = rivet_hole(rivet_type(v), _d(v, "rivet_diameter_mm"))
    if hole is None:
        raise ValueError(f"no {rivet_type(v)} rivet Φ{_d(v, 'rivet_diameter_mm')} in the tables")
    n, p, e1 = int(v["rivet_count"]), float(v["pitch_mm"]), float(v["edge_distance_mm"])
    t1, t2 = _sheets(v)
    length = float(v.get("sheet_length_mm") or 50)
    return {"d0": hole[0], "n": n, "p": p, "e1": e1, "e2": _e2(v), "t1": t1, "t2": t2, "L": max(length, 2 * e1),
            "W": (n - 1) * p + 2 * _e2(v), "ys": [(i - (n - 1) / 2) * p for i in range(n)]}


def lap_frames(v: Values):
    x = lap_dims(v)
    top = x["t1"] + x["t2"]
    return {"rivet_holes": ("hole", [Frame((0, y, top), UP, PX) for y in x["ys"]]), "top": ("plane", [Frame((0, 0, top), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "axis": ("axis", [Frame((0, 0, 0), UP, PX)])}


def lap_gen(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos

    x = lap_dims(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    lower = Pos(-x["e1"] + x["L"] / 2, 0, 0) * Box(x["L"], x["W"], x["t1"], align=mn)
    upper = Pos(x["e1"] - x["L"] / 2, 0, x["t1"]) * Box(x["L"], x["W"], x["t2"], align=mn)
    for y in x["ys"]:
        lower -= Pos(0, y, 0) * Cylinder(x["d0"] / 2, x["t1"], align=mn)
        upper -= Pos(0, y, x["t1"]) * Cylinder(x["d0"] / 2, x["t2"], align=mn)
    return Compound([lower, upper])


def lap_bbox(v: Values):
    x = lap_dims(v)
    return 2 * x["L"] - 2 * x["e1"], x["W"], x["t1"] + x["t2"]


def lap_looked_up(v: Values) -> list[tuple]:
    lim = limits(v)
    if lim is None or any(v.get(p) is None for p in ("rivet_count", "pitch_mm", "edge_distance_mm")):
        return []
    x = lap_dims(v)
    hole_rule = f"{BLIND} Φ{_d(v, 'rivet_diameter_mm')} hole {x['d0']:g} max (table 6-2-16)" if rivet_type(v) == "blind" else f"{HOLES} Φ{_d(v, 'rivet_diameter_mm')} fine assembly (table 6-2-4)"
    out = [("hole_diameter_mm", "钉孔直径 d0", x["d0"], "mm", hole_rule),
           ("thinner_sheet_mm", "较薄板厚 δ", min(x["t1"], x["t2"]), "mm", "the thinner sheet"),
           ("side_edge_mm", "边距 e2", x["e2"], "mm", "stated" if v.get("side_edge_mm") else "= e1"),
           ("overlap_mm", "搭接长度", 2 * x["e1"], "mm", "single row: 2 e1"), ("sheet_width_mm", "板宽", x["W"], "mm", "(n - 1) t + 2 e2")]
    for k, (lo, hi, rule) in lim.items():
        out.append((f"{PARAM[k][0]}_range", f"{PARAM[k][1]}允许范围", f"{lo:.2f}~{hi:.2f}", "mm", f"{rule} (GB/T 152.1 table 6-2-2)"))
    if str(v.get("sheet_material") or "aluminum") != "steel":
        rec = _rule("nonferrous_diameter")
        out.append(("recommended_diameter_mm", "推荐铆钉直径", round(rec["factor"] * min(x["t1"], x["t2"]) + rec["plus_mm"], 2), "mm",
                    f"d = {rec['factor']:g}δ + {rec['plus_mm']:g} for non-ferrous sheets (table 6-2-2 note 3, a recommendation)"))
    if rivet_type(v) == "blind":
        r = _ok(BLIND, _d(v, "rivet_diameter_mm"))
        out.append(("joint_shear_N", "铆缝抗剪载荷（10 级）", r["shear_10_N"] * x["n"], "N", f"{x['n']} x {r['shear_10_N']:g} N single shear (table 6-2-16, grade 10)"))
    return out


# ---- rivet ----------------------------------------------------------------------------------------

def rivet_row(v: Values) -> dict | None:
    """The rivet's table row, hole and length: blind, the stated length or the shortest table length whose
    recommended grip range holds the grip (table 6-2-16); solid, l = Σδ + 1.4d (non-ferrous) or
    1.12Σδ + 1.4d (steel) (table 6-2-3), rounded up to the l series of GB/T 867, or the stated length."""
    d, typ = _d(v, "diameter_mm"), rivet_type(v)
    hole = rivet_hole(typ, d)
    if hole is None or v.get("grip_mm") is None:
        return None
    d0, r = hole
    grip = float(v["grip_mm"])
    if typ == "blind":
        i = (r["lengths"].index(float(v["length_mm"])) if v.get("length_mm") and float(v["length_mm"]) in r["lengths"]
             else None if v.get("length_mm") else next((j for j, (lo, hi) in enumerate(r["grip"]) if lo - 1e-9 <= grip <= hi + 1e-9), None))
        if i is None:
            return None
        return {"row": r, "type": typ, "d0": d0, "l": r["lengths"][i], "grip_range": tuple(r["grip"][i]), "grip": grip,
                "dk": r["dk_max"], "k": r["k_max"], "d": r["d"]}
    steel = str(v.get("material") or "aluminum") == "steel"
    need = (1.12 if steel else 1.0) * grip + 1.4 * r["d"]
    length = float(v["length_mm"]) if v.get("length_mm") else next((l for l in r["lengths"] if l >= need - 1e-9), None)
    if length is None or length not in r["lengths"]:
        return None
    return {"row": r, "type": typ, "d0": d0, "l": length, "need": need, "grip": grip, "dk": r["dk"], "k": r["k"], "d": r["d"], "steel": steel}


def rivet_problems(v: Values, grip: float | None = None) -> list[str]:
    """Self-checks: the mated joint's total thickness equals the stated grip; a blind rivet's grip lies in
    its length's recommended range (table 6-2-16); a solid rivet's length meets table 6-2-3 and the grip
    is at most 5d."""
    x = rivet_row(v)
    if x is None:
        return [f"no {rivet_type(v)} rivet Φ{_d(v, 'diameter_mm')} for grip {v.get('grip_mm')}"]
    out = []
    if grip is not None and abs(grip - x["grip"]) > 1e-6:
        out.append(f"grip_mm {x['grip']:g} != joint thickness {grip:g}")
    g = grip if grip is not None else x["grip"]
    if x["type"] == "blind":
        lo, hi = x["grip_range"]
        if not lo - 1e-9 <= g <= hi + 1e-9:
            out.append(f"grip {g:g} outside {lo:g}..{hi:g} of l {x['l']:g} (table 6-2-16)")
    else:
        if x["l"] < x["need"] - 1e-9:
            out.append(f"l {x['l']:g} < {'1.12' if x['steel'] else ''}Σδ + 1.4d = {x['need']:.2f} (table 6-2-3)")
        if g > 5 * x["d"] + 1e-9:
            out.append(f"Σδ {g:g} > 5d = {5 * x['d']:g} (table 6-2-3)")
    return out


def _rivet_conflicts(v: Values) -> list[tuple[str, str, list]]:
    d, typ = _d(v, "diameter_mm"), rivet_type(v)
    if not d:
        return []
    hole = rivet_hole(typ, d)
    if hole is None:
        std = BLIND if typ == "blind" else f"{SOLID} / {HOLES}"
        return [("diameter_mm", f"{std} 没有 Φ{d} 的{'抽芯' if typ == 'blind' else '实心'}铆钉，需取标准规格", _options(typ, float(d)))]
    if v.get("grip_mm") is None:
        return []
    r, grip = hole[1], float(v["grip_mm"])
    if typ == "blind":
        fits = [l for l, (lo, hi) in zip(r["lengths"], r["grip"]) if lo - 1e-9 <= grip <= hi + 1e-9]
        if v.get("length_mm") and float(v["length_mm"]) not in fits:
            return [("length_mm", f"{BLIND} Φ{d} l = {float(v['length_mm']):g} mm 的推荐铆接范围不含 {grip:g} mm（表 6-2-16）",
                     [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(fits)])]
        if not fits:
            ok = [x for x in library.rows(BLIND) if any(lo <= grip <= hi for lo, hi in x["grip"])]
            return [("diameter_mm", f"{BLIND} Φ{d} 没有铆接 {grip:g} mm 的长度（推荐铆接范围 {r['grip'][0][0]:g}~{r['grip'][-1][1]:g} mm，表 6-2-16）",
                     [(f"Φ{x['designation']}", x["designation"], i == 0) for i, x in enumerate(ok[:3])])]
        return []
    if grip > 5 * r["d"] + 1e-9:
        return [("grip_mm", f"实心铆钉被连接件总厚度 Σδ = {grip:g} mm 超过 5d = {5 * r['d']:g} mm（表 6-2-3）", [])]
    x = rivet_row(v)
    if x is None or x["l"] < x["need"] - 1e-9:
        need = (1.12 if str(v.get("material") or "aluminum") == "steel" else 1.0) * grip + 1.4 * r["d"]
        ok = [l for l in r["lengths"] if l >= need - 1e-9][:3]
        return [("length_mm", f"{SOLID} Φ{d} 需 l ≥ {need:.2f} mm（表 6-2-3），长度范围 {r['lengths'][0]:g}~{r['lengths'][-1]:g} mm",
                 [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(ok)])]
    return []


def _rivet(v: Values) -> dict:
    x = rivet_row(v)
    if x is None:
        raise ValueError(f"no {rivet_type(v)} rivet Φ{_d(v, 'diameter_mm')} for grip {v.get('grip_mm')}")
    return x


def rivet_frames(v: Values):
    x = _rivet(v)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "seat": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "head": ("plane", [Frame((0, 0, x["k"]), UP, PX)]), "tail": ("plane", [Frame((0, 0, -x["l"]), DOWN, PX)])}


def rivet_gen(v: Values):
    from build123d import Align, Box, Cylinder, Pos, Sphere

    x = _rivet(v)
    a, k = x["dk"] / 2, x["k"]
    radius = (a * a + k * k) / (2 * k)
    cap = Pos(0, 0, k - radius) * Sphere(radius)
    cap = cap & (Pos(0, 0, k / 2) * Box(2 * radius + 1, 2 * radius + 1, k))
    shank = Cylinder(x["d"] / 2, x["l"], align=(Align.CENTER, Align.CENTER, Align.MAX))
    return cap + shank


def rivet_bbox(v: Values):
    x = _rivet(v)
    return x["dk"], x["dk"], x["k"] + x["l"]


def rivet_looked_up(v: Values) -> list[tuple]:
    x = rivet_row(v)
    if x is None:
        return []
    d = _d(v, "diameter_mm")
    if x["type"] == "blind":
        r = x["row"]
        rule = f"{BLIND} Φ{d}x{x['l']:g} (table 6-2-16)"
        return [("length_mm", "公称长度 l", x["l"], "mm", rule if v.get("length_mm") else f"shortest length whose grip range holds {x['grip']:g}; {rule}"),
                ("grip_range_mm", "推荐铆接范围", f"{x['grip_range'][0]:g}~{x['grip_range'][1]:g}", "mm", rule),
                ("hole_diameter_mm", "铆钉孔直径", f"{r['hole_min']:g}~{r['hole_max']:g}", "mm", rule),
                ("head_diameter_mm", "头部直径 dk", r["dk_max"], "mm", rule), ("head_height_mm", "头高 k", r["k_max"], "mm", rule),
                ("blind_side_mm", "盲区长度 b max", r["l_max"][r["lengths"].index(x["l"])] + r["b_extra"], "mm", f"l_max + {r['b_extra']:g} ({rule})"),
                ("shear_load_N", "剪切载荷（10 级）", r["shear_10_N"], "N", rule), ("tensile_load_N", "拉力载荷（10 级）", r["tensile_10_N"], "N", rule)]
    r = x["row"]
    rule = f"{SOLID} {d}x{x['l']:g} (table 6-2-12)"
    formula = f"{'1.12' if x['steel'] else ''}Σδ + 1.4d = {x['need']:.2f} (table 6-2-3, {'steel' if x['steel'] else 'non-ferrous'})"
    return [("length_mm", "公称长度 l", x["l"], "mm", rule if v.get("length_mm") else f"{formula} -> l series; {rule}"),
            ("hole_diameter_mm", "钉孔直径 d0", x["d0"], "mm", f"{HOLES} Φ{d} fine assembly (table 6-2-4)"),
            ("head_diameter_mm", "头部直径 dk", r["dk"], "mm", rule), ("head_height_mm", "头高 k", r["k"], "mm", rule),
            ("head_radius_mm", "球半径 R", r["R"], "mm", rule)]


def specs(P, M) -> dict[str, Any]:
    return {
        "riveted_lap": M("Single row riveted lap joint of two sheets (GB/T 152.1 pitch, edge distances and holes)", [
            P("rivet_type", "铆钉类型", None, "str", default="blind", choices=TYPES),
            P("rivet_diameter_mm", "铆钉直径 d", required=True, options=lambda v: _options(rivet_type(v), 4)),
            P("sheet_thickness_mm", "板厚", required=True), P("second_sheet_thickness_mm", "第二块板厚（默认同板厚）"),
            P("sheet_material", "板材", None, "str", default="aluminum", choices=MATERIALS),
            P("rivet_count", "铆钉数", None, "int", required=True),
            P("pitch_mm", "铆钉间距 t", required=True, options=lambda v: _range_options(v, "pitch")),
            P("edge_distance_mm", "边距 e1（平行于载荷，钉心到板边）", required=True, options=lambda v: _range_options(v, "e1")),
            P("side_edge_mm", "边距 e2（垂直于载荷，默认同 e1）"), P("sheet_length_mm", "每块板沿载荷方向长度", default=50)],
            lap_frames, lap_gen, lap_bbox,
            "rivet_holes (one row along Y at x = 0, entering from the top face z = both sheets: mate a rivet's axis coaxial to it, the copies "
            "go to every hole), top, bottom; the load runs along X, the lower sheet from x = -e1 to +X, the upper from x = +e1 to -X; "
            "hole d0, pitch and edge limits come from GB/T 152.1 (note 3 minima for aluminium sheets)",
            conflicts=_lap_conflicts, looked_up=lap_looked_up),
        "rivet": M("Blind rivet (GB/T 12618.1) or half round head solid rivet (GB/T 867)", [
            P("rivet_type", "铆钉类型", None, "str", default="blind", choices=TYPES),
            P("diameter_mm", "铆钉直径 d", required=True, options=lambda v: _options(rivet_type(v), 4)),
            P("grip_mm", "铆接厚度（被连接件总厚度 Σδ）", required=True),
            P("material", "铆钉材料（实心铆钉长度公式）", None, "str", default="aluminum", choices=MATERIALS), P("length_mm", "公称长度 l")],
            rivet_frames, rivet_gen, rivet_bbox,
            "axis (z = 0 at the head seat, +Z out of the joint: mate coaxial to a riveted_lap's rivet_holes, copies go to every hole), "
            "seat, head, tail (shank end before setting); length from the grip ranges (blind) or l = Σδ + 1.4d (solid)",
            conflicts=_rivet_conflicts, looked_up=rivet_looked_up),
    }
