"""Pipe flange joints (GB/T 9116 slip-on flanges with hub, handbook vol. 2 tables 10-2-64/65 with
the raised faces of table 10-2-40) and compression fittings (GB/T 3737 straight couplings and
GB/T 3740 elbows, vol. 5 tables 21-8-28/29).

Flange joint: axis Z, the gasket centred on z = 0, flange "a" above and flange "b" below (mirrored),
raised face against the gasket. C and H are measured from the raised sealing face including f1 (figure
10-2-20). Bolt holes: n x L on K, straddling the centre lines (half a pitch off X, as drawn); the
bolt_holes set enters the top face of flange a and passes both flanges and the gasket gap.
Table values: D, K, L, n, bolt, C, H, N, B and pipe OD A (series I or II), raised face d and f1.
Gasket thickness T = 3 mm is the value the handbook's bolt length formula takes (p1690, "一般取
T=3mm"). Engineering assumptions, labelled: the flat gasket covers the raised face (OD d, bore B,
the handbook prints no gasket table); a pipe, when given, ends at the middle of the flange plate
(slip-on pipes are set back from the face for the inner fillet weld). User dimensions: pipe wall and
length. Simplified: straight hub without the r fillet, no welds.

GB/T 9119 plate slip-on flanges appear in type, tolerance and mass tables, but these do not
give the nominal plate dimensions. flange_type PL raises a conflict and
offers SO instead of borrowing SO thicknesses.

Compression fittings: a straight coupling lies along Z centred on z = 0; an elbow has its arms on
+X and +Z with the corner on the origin. Table values: thread D, bore d1, L6/L6c, S, S1 and a3
(straight), L7/L7c, l5 and S2 (elbow). Interpretations, labelled: a3 is the unthreaded centre of
the straight body that carries the S1 hexagon; the elbow thread is the minimum l5 back from L7 and
the forged S2 body is square up to it. Assumptions: nuts start 0.5 mm clear of the body
shoulder and end at L6c/2 or L7c; tube sockets of D0 run the thread length. Simplified: plain
cylinders for threads, no cutting ring (GB/T 3759) or 24 degree cone.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from . import standards as S
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
FLANGE, FACE, FITTING = "GB/T 9116", "GB/T 9112 raised face", "GB/T 3737"
GASKET_T = 3.0  # handbook vol. 2 p1690: T, gasket thickness, generally 3 mm
PNS = ("10", "16")
FLANGE_TYPES = ("SO", "PL")
SERIES = ("I", "II")
FIT_SERIES = ("LL", "L", "S")
SHAPES = ("straight", "elbow")
NUT_GAP = 0.5  # assumption: nut clear of the body shoulder


def _ok(r):
    return r if r and r.get("status") != "unverified" else None


def _num(v, k, default=None):
    return float(v[k]) if v.get(k) is not None else default


def _options(values, current, fmt=lambda x: f"{x:g}"):
    ranked = sorted(values, key=lambda x: abs(x - current))
    return [(fmt(x), fmt(x), i == 0) for i, x in enumerate(ranked[:4])]


def flange_row(v: Values) -> dict | None:
    return _ok(library.get(FLANGE, f"DN{v.get('dn')} PN{v.get('pn')}"))


def joint(v: Values) -> dict:
    r = flange_row(v)
    s = v.get("pipe_series") or "I"
    T = _num(v, "gasket_thickness_mm", GASKET_T)
    return {"r": r, "A": r[f"A_{s}"], "B": r[f"B_{s}"], "N": r[f"N_{s}"], "T": T, "f1": r["f1"], "C": r["C"], "H": r["H"],
            "face": T / 2, "plate": T / 2 + r["f1"], "top": T / 2 + r["C"], "hub": T / 2 + r["H"],
            "pipe_len": _num(v, "pipe_length_mm", 0.0), "wall": _num(v, "pipe_wall_mm")}


def bolt_points(r: dict) -> list[tuple[float, float]]:
    n, k = int(r["n"]), r["K"] / 2
    return [(k * math.cos(math.pi * (2 * i + 1) / n), k * math.sin(math.pi * (2 * i + 1) / n)) for i in range(n)]


def flange_conflicts(v: Values) -> list[tuple[str, str, list]]:
    out = []
    if (v.get("flange_type") or "SO") == "PL":
        out.append(("flange_type", "手册的类型、公差及质量表列有 GB/T 9119 板式平焊法兰（PL），未给出其公称尺寸表；"
                                   "不借用带颈平焊法兰的厚度，可改用手册给出全部尺寸的 GB/T 9116 带颈平焊法兰（SO）", [("SO 带颈平焊（GB/T 9116）", "SO", True)]))
    if v.get("pn") is not None and str(v["pn"]) not in PNS:
        out.append(("pn", "手册带颈平焊法兰尺寸表此处只收录 PN10、PN16（表 10-2-64/65）", [(f"PN{p}", p, p == "16") for p in PNS]))
    elif v.get("dn") is not None and v.get("pn") is not None and flange_row(v) is None:
        dns = sorted({r["DN"] for r in library.rows(FLANGE) if _ok(r)})
        out.append(("dn", "公称尺寸不在表 10-2-64/65（DN10~600）中", _options(dns, float(v["dn"]))))
    if out or flange_row(v) is None or (v.get("pipe_series") or "I") not in SERIES:
        return out
    r = flange_row(v)
    if v.get("bolt_size") is not None and str(v["bolt_size"]).upper().replace(" ", "") != r["bolt"]:
        out.append(("bolt_size", f"DN{r['DN']} PN{r['PN']} 法兰用 {r['n']} 个 {r['bolt']} 螺栓（表 10-2-{64 if r['PN'] == 10 else 65}），不替换", [(r["bolt"], r["bolt"], True)]))
    if v.get("bolt_count") is not None and int(v["bolt_count"]) != r["n"]:
        out.append(("bolt_count", f"DN{r['DN']} PN{r['PN']} 法兰螺栓孔数为 {r['n']}", [(str(r["n"]), str(r["n"]), True)]))
    J = joint(v)
    if J["pipe_len"] > 0:
        if J["wall"] is None:
            out.append(("pipe_wall_mm", f"给出钢管长度时需给出壁厚（钢管外径 A={J['A']:g} 来自表，壁厚手册未定）", []))
        elif not 0 < J["wall"] < J["A"] / 2:
            out.append(("pipe_wall_mm", f"壁厚须在 0 与 A/2={J['A'] / 2:g} mm 之间", []))
    if not 0 < J["T"] < J["C"]:
        out.append(("gasket_thickness_mm", "垫片厚度须大于 0（手册一般取 3 mm）", [("3", "3", True)]))
    return out


def flange_looked_up(v: Values) -> list[tuple]:
    r = flange_row(v)
    if r is None or (v.get("flange_type") or "SO") != "SO":
        return []
    s = v.get("pipe_series") or "I"
    src = f"handbook table 10-2-{64 if r['PN'] == 10 else 65} (GB/T 9116), DN{r['DN']} PN{r['PN']}"
    return [("flange_od_mm", "法兰外径 D", r["D"], "mm", src), ("bolt_circle_mm", "螺栓孔中心圆 K", r["K"], "mm", src),
            ("bolt_hole_mm", "螺栓孔 L", r["L"], "mm", src), ("bolt_count", "螺栓数 n", r["n"], None, src), ("bolt_size", "螺栓", r["bolt"], None, src),
            ("flange_thickness_mm", "法兰厚 C", r["C"], "mm", src), ("flange_height_mm", "法兰高 H", r["H"], "mm", src),
            ("pipe_od_mm", f"钢管外径 A（系列 {s}）", r[f"A_{s}"], "mm", src), ("flange_bore_mm", f"法兰内径 B（系列 {s}）", r[f"B_{s}"], "mm", src),
            ("raised_face_mm", "突面直径 d", r["d"], "mm", "handbook table 10-2-40"), ("raised_face_height_mm", "突面高 f1", r["f1"], "mm", "handbook table 10-2-40"),
            ("gasket_thickness_mm", "垫片厚 T", _num(v, "gasket_thickness_mm", GASKET_T), "mm", "handbook p1690: T generally 3 mm"),
            ("gasket", "垫片（假定）", f"{r['d']:g} x {r[f'B_{s}']:g} x {_num(v, 'gasket_thickness_mm', GASKET_T):g}", None, "assumption: flat gasket over the raised face, bore B")]


def flange_holes(v: Values):
    from .engine import HoleSet

    J = joint(v)
    r = J["r"]
    return {"bolt_holes": HoleSet([((x, y, J["top"]), DOWN) for x, y in bolt_points(r)], 2 * J["top"], r["bolt"], "clearance", r["L"])}


def flange_frames(v: Values):
    from .engine import hole_frames_of

    J = joint(v)
    end = max(J["hub"], J["plate"] + J["C"] / 2 + J["pipe_len"]) if J["pipe_len"] else J["hub"]
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "gasket": ("plane", [Frame((0, 0, 0), UP, PX)]),
            "pipe_a": ("axis", [Frame((0, 0, end), UP, PX)]), "pipe_b": ("axis", [Frame((0, 0, -end), DOWN, PX)]),
            **hole_frames_of(flange_holes(v))}


def _flange(J: dict, sign: int):
    from build123d import Align, Cylinder, Pos

    r = J["r"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)

    def seg(z0, z1, rad):
        lo, hi = sorted((sign * z0, sign * z1))
        return Pos(0, 0, lo) * Cylinder(rad, hi - lo, align=mn)

    body = seg(J["face"], J["plate"], r["d"] / 2) + seg(J["plate"], J["top"], r["D"] / 2) + seg(J["top"], J["hub"], J["N"] / 2)
    body -= seg(J["face"], J["hub"], J["B"] / 2)
    for x, y in bolt_points(r):
        lo, hi = sorted((sign * J["plate"], sign * J["top"]))
        body -= Pos(x, y, lo) * Cylinder(r["L"] / 2, hi - lo, align=mn)
    return body


def flange_generate(v: Values):
    from build123d import Align, Compound, Cylinder, Pos

    J = joint(v)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    gasket = Pos(0, 0, -J["T"] / 2) * (Cylinder(J["r"]["d"] / 2, J["T"], align=mn) - Cylinder(J["B"] / 2, J["T"], align=mn))
    parts = [_flange(J, 1), _flange(J, -1), gasket]
    if J["pipe_len"] > 0:
        z0 = J["plate"] + J["C"] / 2
        tube = Cylinder(J["A"] / 2, J["pipe_len"], align=mn) - Cylinder(J["A"] / 2 - J["wall"], J["pipe_len"], align=mn)
        parts += [Pos(0, 0, z0) * tube, Pos(0, 0, -z0 - J["pipe_len"]) * tube]
    return Compound(children=parts)


def flange_bbox(v: Values):
    J = joint(v)
    end = max(J["hub"], J["plate"] + J["C"] / 2 + J["pipe_len"]) if J["pipe_len"] else J["hub"]
    return J["r"]["D"], J["r"]["D"], 2 * end


def flange_checks(v: Values) -> list[tuple[str, bool, str]]:
    J = joint(v)
    r = J["r"]
    out = [("dims_from_standard", 0 < J["f1"] < J["C"] < J["H"] and J["A"] < J["B"] < J["N"] and r["K"] + r["L"] < r["D"],
            f"GB/T 9116 DN{r['DN']} PN{r['PN']}: D {r['D']:g}, K {r['K']:g}, {r['n']} x Ø{r['L']:g} for {r['bolt']}, C {r['C']:g}, H {r['H']:g}, N {J['N']:g}, "
            f"B {J['B']:g} over pipe A {J['A']:g}; raised face d {r['d']:g} x f1 {r['f1']:g} (table 10-2-40); connection dimensions equal the GB/T 9113 table of the same PN")]
    upper = sorted((round(x, 6), round(y, 6)) for x, y in bolt_points(r))
    lower = sorted((round(x, 6) + 0.0, round(-y, 6) + 0.0) for x, y in bolt_points(r))  # flange b is flange a turned over about X
    clear = r["K"] - r["L"] > max(J["N"], r["d"])
    out.append(("bolt_holes_aligned", upper == lower and clear,
                f"{r['n']} holes on K {r['K']:g} coincide in both flanges; bolt holes clear the hub N {J['N']:g} and raised face d {r['d']:g} (K - L = {r['K'] - r['L']:g})"))
    out.append(("gasket_seated", J["B"] <= r["d"] < r["K"] - r["L"] and J["T"] > 0,
                f"gasket {r['d']:g} x {J['B']:g} x {J['T']:g} on the raised faces, inside the bolt holes"))
    if J["pipe_len"] > 0:
        out.append(("pipe_fits_bore", J["B"] > J["A"], f"pipe A {J['A']:g} in bore B {J['B']:g}: clearance {J['B'] - J['A']:g} mm for the slip-on weld"))
    return out


def fitting_row(v: Values) -> dict | None:
    return _ok(library.get(FITTING, f"{v.get('series') or ''}{float(v.get('tube_od_mm') or 0):g}"))


def fitting_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("tube_od_mm") is None or v.get("series") is None:
        return []
    if v["series"] not in FIT_SERIES:
        return [("series", "卡套式管接头系列为 LL、L、S", [(s, s, s == "L") for s in FIT_SERIES])]
    out = []
    if fitting_row(v) is None:
        ods = [r["D0"] for r in library.rows(FITTING) if r["series"] == v["series"] and _ok(r)]
        other = [r["series"] for r in library.rows(FITTING) if r["D0"] == float(v["tube_od_mm"]) and _ok(r)]
        why = f"{v['series']} 系列没有外径 {float(v['tube_od_mm']):g} 的管子" + (f"（{'、'.join(other)} 系列有）" if other else "")
        out.append(("tube_od_mm", why + "，见表 21-8-28/29", _options(ods, float(v["tube_od_mm"]))))
        return out
    r = fitting_row(v)
    if _num(v, "tube_length_mm", 0) > 0:
        wall = _num(v, "tube_wall_mm")
        if wall is None or not 0 < wall < r["D0"] / 2:
            out.append(("tube_wall_mm", f"给出管长时需给出 0~{r['D0'] / 2:g} mm 的管壁厚（手册未定）", []))
    return out


def fitting_layout(v: Values) -> dict:
    r = fitting_row(v)
    elbow = (v.get("shape") or "straight") == "elbow"
    th = S.thread(r["D"].split("x")[0])["d"] if S.thread(r["D"].split("x")[0]) else float(r["D"][1:].split("x")[0])
    if elbow:
        shoulder, end, nut_end, body_w = r["L7"] - r["l5"], r["L7"], r["L7c"], r["S2_forged"]
    else:
        shoulder, end, nut_end, body_w = r["a3"] / 2, r["L6"] / 2, r["L6c"] / 2, r["S1"]
    return {"r": r, "elbow": elbow, "th": th, "shoulder": shoulder, "end": end, "nut_in": shoulder + NUT_GAP, "nut_end": nut_end,
            "body_w": body_w, "tube_len": _num(v, "tube_length_mm", 0.0), "wall": _num(v, "tube_wall_mm")}


def fitting_looked_up(v: Values) -> list[tuple]:
    r = fitting_row(v)
    if r is None:
        return []
    elbow = (v.get("shape") or "straight") == "elbow"
    src = f"handbook table 21-8-{29 if elbow else 28} ({'GB/T 3740' if elbow else 'GB/T 3737'}), {r['designation']}"
    out = [("designation", "标记", f"管接头 {'GB/T 3740' if elbow else 'GB/T 3737'} {r['designation']}", None, src),
           ("max_pressure_mpa", "最大工作压力", r["pmax"], "MPa", src), ("body_thread", "螺纹 D", r["D"], None, src), ("bore_mm", "通径 d1", r["d1"], "mm", src),
           ("nut_across_flats_mm", "螺母 S", r["S"], "mm", src)]
    if elbow:
        out += [("arm_length_mm", "L7", r["L7"], "mm", src), ("arm_with_nut_mm", "L7c", r["L7c"], "mm", src), ("thread_length_mm", "l5 min", r["l5"], "mm", src),
                ("body_width_mm", "S2（锻制）", r["S2_forged"], "mm", src)]
    else:
        out += [("body_length_mm", "L6", r["L6"], "mm", src), ("length_with_nuts_mm", "L6c", r["L6c"], "mm", src), ("body_hex_mm", "S1", r["S1"], "mm", src)]
    return out


def fitting_frames(v: Values):
    L = fitting_layout(v)
    if L["elbow"]:
        return {"end_x": ("axis", [Frame((L["end"], 0, 0), PX, UP)]), "end_z": ("axis", [Frame((0, 0, L["end"]), UP, PX)]),
                "corner": ("axis", [Frame((0, 0, 0), UP, PX)])}
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "end_a": ("axis", [Frame((0, 0, L["end"]), UP, PX)]),
            "end_b": ("axis", [Frame((0, 0, -L["end"]), DOWN, PX)])}


def _arm(L: dict):
    """One fitting end along +Z: thread, nut, socket, optional tube (the body is added by the caller)."""
    from build123d import Align, Cylinder, Pos, RegularPolygon, extrude

    r = L["r"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    thread = Pos(0, 0, L["shoulder"]) * Cylinder(L["th"] / 2, L["end"] - L["shoulder"], align=mn)
    nut = Pos(0, 0, L["nut_in"]) * extrude(RegularPolygon(r["S"] / 2, 6, major_radius=False), L["nut_end"] - L["nut_in"])
    nut -= Pos(0, 0, L["nut_in"]) * Cylinder(L["th"] / 2, L["end"] - L["nut_in"], align=mn)
    nut -= Pos(0, 0, L["end"]) * Cylinder(r["D0"] / 2, L["nut_end"] - L["end"], align=mn)
    socket = Pos(0, 0, L["shoulder"]) * Cylinder(r["D0"] / 2, L["end"] - L["shoulder"], align=mn)
    tube = None
    if L["tube_len"] > 0:
        tube = Pos(0, 0, L["shoulder"]) * (Cylinder(r["D0"] / 2, L["tube_len"], align=mn) - Cylinder(r["D0"] / 2 - L["wall"], L["tube_len"], align=mn))
    return thread, nut, socket, tube


def fitting_generate(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos, RegularPolygon, Rot, extrude

    L = fitting_layout(v)
    r = L["r"]
    thread, nut, socket, tube = _arm(L)
    if L["elbow"]:
        w, sh = L["body_w"], L["shoulder"]
        body = Pos(0, 0, -w / 2) * Box(w, w, sh + w / 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
        body += Pos(-w / 2, 0, 0) * Box(sh + w / 2, w, w, align=(Align.MIN, Align.CENTER, Align.CENTER))
        turn = [Rot(0, 0, 0), Rot(0, 90, 0)]  # +Z arm, then the same arm turned onto +X
        for t in turn:
            body += t * thread
            body -= t * socket
            body -= t * Cylinder(r["d1"] / 2, 2 * sh, align=(Align.CENTER, Align.CENTER, Align.MIN))
        parts = [body] + [t * nut for t in turn] + ([t * tube for t in turn] if tube else [])
        return Compound(children=parts)
    sh = L["shoulder"]
    body = Pos(0, 0, -sh) * extrude(RegularPolygon(r["S1"] / 2, 6, major_radius=False), 2 * sh)
    flip = Rot(180, 0, 0)
    for t in (Rot(0, 0, 0), flip):
        body += t * thread
        body -= t * socket
    body -= Cylinder(r["d1"] / 2, 2 * L["end"])
    parts = [body, nut, flip * nut] + ([tube, flip * tube] if tube else [])
    return Compound(children=parts)


def fitting_bbox(v: Values):
    L = fitting_layout(v)
    r = L["r"]
    corner = r["S"] / math.sqrt(3)
    reach = max(L["nut_end"], L["shoulder"] + L["tube_len"])
    if L["elbow"]:
        back = max(L["body_w"] / 2, corner)
        return reach + back, max(L["body_w"], r["S"]), reach + back
    return 2 * max(corner, r["S1"] / math.sqrt(3)), max(r["S"], r["S1"]), 2 * reach


def fitting_checks(v: Values) -> list[tuple[str, bool, str]]:
    L = fitting_layout(v)
    r = L["r"]
    std = "GB/T 3740" if L["elbow"] else "GB/T 3737"
    out = [("dims_from_standard", 0 < L["shoulder"] < L["end"] < L["nut_end"] and r["D0"] < L["th"] < r["S"], f"{std} {r['designation']} ({r['pmax']:g} MPa): thread {r['D']}, d1 {r['d1']:g}, nut S {r['S']:g}, "
                                        + (f"L7 {r['L7']:g}, L7c {r['L7c']:g}, l5 {r['l5']:g}, S2 {r['S2_forged']:g}" if L["elbow"] else f"L6 {r['L6']:g}, L6c {r['L6c']:g}, S1 {r['S1']:g}")
                                        + "; thread, d1 and S agree between tables 21-8-28 and 21-8-29")]
    out.append(("tube_seated", r["d1"] < r["D0"] < L["th"] and L["shoulder"] < L["end"],
                f"tube Ø{r['D0']:g} in a {L['end'] - L['shoulder']:g} mm socket inside thread {r['D']}, bore d1 {r['d1']:g} smaller than the tube"))
    out.append(("nut_on_thread", L["shoulder"] < L["nut_in"] < L["end"] < L["nut_end"],
                f"nut S {r['S']:g} from {L['nut_in']:g} to {L['nut_end']:g} engages the thread {L['shoulder']:g}..{L['end']:g}"))
    return out


def specs(P, M):
    return {
        "pipe_flange_joint": M("Pair of GB/T 9116 slip-on pipe flanges with gasket (handbook tables 10-2-64/65, 10-2-40)", [
            P("dn", "公称尺寸 DN", None, "int", required=True), P("pn", "公称压力 PN（10/16）", None, "str", required=True, choices=PNS),
            P("flange_type", "法兰类型（SO 带颈平焊；PL 板式平焊手册无尺寸表）", None, "str", default="SO", choices=FLANGE_TYPES),
            P("pipe_series", "钢管系列（Ⅰ/Ⅱ）", None, "str", default="I", choices=SERIES), P("bolt_size", "螺栓规格（核对用）", None, "str"),
            P("bolt_count", "螺栓数（核对用）", None, "int"), P("gasket_thickness_mm", "垫片厚 T（手册一般取 3）", default=GASKET_T),
            P("pipe_length_mm", "钢管伸出长（可选）", default=0), P("pipe_wall_mm", "钢管壁厚（给出管长时必填）")],
            flange_frames, flange_generate, flange_bbox,
            "axis (Z, gasket centred at 0); gasket (mid-plane); pipe_a / pipe_b (pipe or hub ends); bolt_holes (n x L clearance holes through both "
            "flanges, entered from the top of flange a: fasten bolts here and nuts below). Straight hubs, gasket over the raised face (assumption).",
            holes=flange_holes, hole_names=("bolt_holes",), conflicts=flange_conflicts, looked_up=flange_looked_up),
        "compression_fitting": M("Compression fitting, GB/T 3737 straight or GB/T 3740 elbow (handbook tables 21-8-28/29)", [
            P("tube_od_mm", "管子外径 D0", required=True), P("series", "系列（LL 轻/L 轻型/S 重型）", None, "str", required=True, choices=FIT_SERIES,
                                                             options=lambda v: [(s, s, s == "L") for s in FIT_SERIES]),
            P("shape", "形式（直通/弯通）", None, "str", default="straight", choices=SHAPES),
            P("tube_length_mm", "管子伸出长（可选）", default=0), P("tube_wall_mm", "管壁厚（给出管长时必填）")],
            fitting_frames, fitting_generate, fitting_bbox,
            "straight: axis (Z, centred), end_a / end_b (body ends); elbow: end_x / end_z (body ends on +X and +Z), corner. Plain threads, "
            "no cutting ring or 24 degree cone.",
            conflicts=fitting_conflicts, looked_up=fitting_looked_up),
    }
