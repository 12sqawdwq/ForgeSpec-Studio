"""Rectangular hydraulic tanks after handbook volume 5 section 21-8 5.2/5.3 (pages 778-779), with a
JB/T 7938 nominal capacity, a TF suction filter (table 21-8-157), an EF air breather (table
21-8-189), a return pipe from the GB/T 2351 tube series and a level gauge.

Axes: X along the length, Y across, Z up, z = 0 on the floor. The body is an open box on legs with
a separate cover; a baffle across the width at x = 0 separates the suction side (x < 0) from the
return side (x > 0, return pipe and breather). The TF filter mounts through the -X end wall with its
body horizontal inside the tank and its head outside, as the series is built for; its axis sits at
the lowest height the 2D rule allows (layout choice). The gauge sits on the -Y wall, centred on the
oil level.

Rules from page 778: bottom at least 150 mm above the floor (GB/T 3766), suction inlet at least 2D
above the bottom and 3D from the walls, return pipe end at least 3D above the bottom and below the
oil level, a breather on the cover and a level gauge. D is read as the pipe the filter outlet
thread M carries (the rule speaks of the pipe diameter). The default oil level, 0.8 of the inner
height, is the proportion page 779 assumes for its heat formula.

User dimensions (no handbook table gives them): outer length, width, height, wall, baffle height,
return pipe OD and the level gauge's centre distance. Engineering assumptions, labelled: 40 mm square
legs, 0.5 mm radial clearance in cover holes, filter flange 8 mm and breather flange 5 mm thick
(not printed), breather cap modelled as a cylinder of the flange diameter, return pipe bore 0.8 OD
projecting 3 OD above the cover, gauge body 30 x 20 mm with 15 mm bosses. Simplified: no flange
bolts, drain plug, cleaning cover, heater or oil pan; the filter is a plain cylinder.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
CAPACITY, BREATHER, FILTER = "JB/T 7938", "EF air breather", "TF suction filter"
TUBE_OD = (4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 32, 34, 38, 40, 42, 50)  # GB/T 2351 rigid tube OD, table 21-1-10
MIN_LEG = 150.0
LEG, HOLE_CLEARANCE, FILTER_FLANGE, BREATHER_FLANGE = 40.0, 0.5, 8.0, 5.0
GAUGE_W, GAUGE_D, BOSS = 30.0, 20.0, 15.0


def _row(std, key):
    r = library.get(std, str(key or ""))
    return r if r and r.get("status") != "unverified" else None


def _num(v, k):
    return None if v.get(k) is None else float(v[k])


def layout(v: Values) -> dict:
    L, W, H, t = (float(v[k]) for k in ("length_mm", "width_mm", "height_mm", "wall_mm"))
    leg = float(v.get("leg_height_mm") or MIN_LEG)
    f, b = _row(FILTER, v["suction_filter"]), _row(BREATHER, v["breather"])
    Li, Wi, Hi = L - 2 * t, W - 2 * t, H - 2 * t
    zb, top = leg + t, leg + H
    level = float(v.get("oil_level_mm") or 0.8 * Hi)
    od = float(v["return_pipe_od_mm"])
    pipe_d = float(re.match(r"M(\d+(?:\.\d+)?)", f["M"]).group(1))
    gauge = float(v["level_gauge_length_mm"])
    return {"L": L, "W": W, "H": H, "t": t, "leg": leg, "Li": Li, "Wi": Wi, "Hi": Hi, "zb": zb, "top": top, "level": level,
            "baffle": float(v["baffle_height_mm"]), "f": f, "b": b, "od": od, "pipe_d": pipe_d, "gauge": gauge,
            "fz": zb + 2 * pipe_d + f["D"] / 2, "f_tip": -L / 2 + f["L1"], "rx": Li / 4, "ry": Wi / 4, "bx": Li / 4, "by": -Wi / 4,
            "r_bottom": zb + 3 * od, "b_bottom": top - b["A"],
            "g_low": zb + level - gauge / 2, "capacity": float(v["capacity_l"])}


def oil_volume_l(lay: dict) -> float:
    """Oil below the level: the inner box less the baffle and the submerged filter, basket and pipe wall."""
    lvl, zb = lay["level"], lay["zb"]
    sub = lambda bottom: max(0.0, min(lvl, lay["top"] - zb) - (bottom - zb))  # noqa: E731 - submerged length
    vol = lay["Li"] * lay["Wi"] * lvl - lay["t"] * lay["Wi"] * min(lay["baffle"], lvl)
    vol -= math.pi * (lay["f"]["D"] / 2) ** 2 * (lay["f"]["L1"] - lay["t"])
    vol -= math.pi * (lay["b"]["a"] / 2) ** 2 * sub(lay["b_bottom"])
    vol -= math.pi / 4 * (lay["od"] ** 2 - (0.8 * lay["od"]) ** 2) * sub(lay["r_bottom"])
    return vol / 1e6


def conflicts(v: Values) -> list[tuple[str, str, list]]:
    out = []
    caps = [r["value"] for r in library.rows(CAPACITY)]
    if v.get("capacity_l") is not None and float(v["capacity_l"]) not in caps and float(v["capacity_l"]) <= 6300:
        near = sorted(caps, key=lambda c: abs(c - float(v["capacity_l"])))[:4]
        out.append(("capacity_l", "公称容量不在 JB/T 7938 系列（表 21-1-9）中", [(f"{c:g} L", f"{c:g}", i == 0) for i, c in enumerate(near)]))
    for name, std in (("suction_filter", FILTER), ("breather", BREATHER)):
        if v.get(name) and _row(std, v[name]) is None:
            out.append((name, f"型号不在手册表 {'21-8-157' if std == FILTER else '21-8-189'} 中", [(r["designation"], r["designation"], i == 0) for i, r in enumerate(library.rows(std))]))
    if v.get("return_pipe_od_mm") is not None and float(v["return_pipe_od_mm"]) not in TUBE_OD:
        out.append(("return_pipe_od_mm", "回油管外径不在 GB/T 2351 硬管系列（表 21-1-10）中", [(f"{d}", f"{d}", d == 32) for d in TUBE_OD if d >= 16]))
    if v.get("leg_height_mm") is not None and float(v["leg_height_mm"]) < MIN_LEG:
        out.append(("leg_height_mm", "GB/T 3766 要求油箱底部离地 150 mm 以上（手册 5.2 节第 9 条）", [("150", "150", True)]))
    needed = ("length_mm", "width_mm", "height_mm", "wall_mm", "baffle_height_mm", "return_pipe_od_mm", "level_gauge_length_mm", "suction_filter", "breather", "capacity_l")
    if out or any(v.get(k) is None for k in needed):
        return out
    lay = layout(v)
    if not 0 < lay["t"] < min(lay["L"], lay["W"], lay["H"]) / 4:
        return [("wall_mm", "壁厚须大于 0 且远小于箱体尺寸", [])]
    if not 0 < lay["level"] < lay["Hi"]:
        out.append(("oil_level_mm", "油面须在箱内", []))
    if not 0 < lay["baffle"] < lay["Hi"]:
        out.append(("baffle_height_mm", "隔板须低于箱内高度", []))
    if not 0 < lay["gauge"] / 2 < min(lay["level"], lay["Hi"] - lay["level"]):
        out.append(("level_gauge_length_mm", "液位计以油面为中心，中心距的一半须小于油面到箱底和箱顶的距离", []))
    if oil_volume_l(lay) < lay["capacity"]:
        out.append(("height_mm", f"油面以下有效油量 {oil_volume_l(lay):.1f} L 小于公称容量 {lay['capacity']:g} L，需加大箱体", []))
    return out


def looked_up(v: Values) -> list[tuple]:
    out = []
    f, b = _row(FILTER, v.get("suction_filter")), _row(BREATHER, v.get("breather"))
    if f:
        src = f"handbook table 21-8-157, {f['designation']}"
        out += [("filter_outlet_thread", "吸油过滤器出口螺纹", f["M"], None, src), ("filter_body_mm", "过滤器筒径 D", f["D"], "mm", src),
                ("filter_length_mm", "法兰内侧长 L1", f["L1"], "mm", src)]
    if b:
        src = f"handbook table 21-8-189, {b['designation']}"
        out += [("breather_basket_mm", "滤清器滤网径 a", b["a"], "mm", src), ("breather_depth_mm", "滤网深 A", b["A"], "mm", src)]
    try:
        if not conflicts(v):
            lay = layout(v)
            out += [("oil_level_used_mm", "油面高度（自箱底）", round(lay["level"], 1), "mm", "user, or 0.8 of the inner height (page 779)"),
                    ("oil_volume_l", "油面以下有效油量", round(oil_volume_l(lay), 1), "L", "inner box below the level less submerged parts")]
    except (KeyError, TypeError, ValueError):
        pass
    return out


def frames(v: Values):
    lay = layout(v)
    return {"floor": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "mount": ("plane", [Frame((0, 0, lay["top"]), UP, PX)]),
            "suction_outlet": ("axis", [Frame((-lay["L"] / 2 - lay["f"]["H"], 0, lay["fz"] + lay["f"]["D"] / 2), UP, PX)]),
            "return_inlet": ("axis", [Frame((lay["rx"], lay["ry"], lay["top"] + 3 * lay["od"]), UP, PX)])}


def generate(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos, Rot

    lay = layout(v)
    L, W, H, t, leg = lay["L"], lay["W"], lay["H"], lay["t"], lay["leg"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    f, b = lay["f"], lay["b"]
    body = Pos(0, 0, leg) * Box(L, W, H - t, align=mn) - Pos(0, 0, lay["zb"]) * Box(lay["Li"], lay["Wi"], H - t, align=mn)
    body += Pos(0, 0, lay["zb"]) * Box(t, lay["Wi"], lay["baffle"], align=mn)
    for sx in (-1, 1):
        for sy in (-1, 1):
            body += Pos(sx * (L - LEG) / 2, sy * (W - LEG) / 2, 0) * Box(LEG, LEG, leg, align=mn)
    cover = Pos(0, 0, lay["top"] - t) * Box(L, W, t, align=mn)
    for x, y, d in ((lay["bx"], lay["by"], b["a"]), (lay["rx"], lay["ry"], lay["od"])):
        cover -= Pos(x, y, lay["top"] - t) * Cylinder(d / 2 + HOLE_CLEARANCE, t, align=mn)
    along_x = Rot(0, 90, 0)
    body -= Pos(-L / 2 + t / 2, 0, lay["fz"]) * along_x * Cylinder(f["D"] / 2 + HOLE_CLEARANCE, t)
    filt = Pos((lay["f_tip"] - L / 2 - f["L2"]) / 2, 0, lay["fz"]) * along_x * Cylinder(f["D"] / 2, f["L1"] + f["L2"])
    filt += Pos(-L / 2 - FILTER_FLANGE / 2, 0, lay["fz"]) * Box(FILTER_FLANGE, f["A"], f["A"])
    breather = Pos(lay["bx"], lay["by"], lay["b_bottom"]) * Cylinder(b["a"] / 2, b["A"], align=mn)
    breather += Pos(lay["bx"], lay["by"], lay["top"]) * Cylinder(b["c"] / 2, BREATHER_FLANGE, align=mn)
    breather += Pos(lay["bx"], lay["by"], lay["top"] + BREATHER_FLANGE) * Cylinder(b["c"] / 2, b["B"] - BREATHER_FLANGE, align=mn)
    length = lay["top"] + 3 * lay["od"] - lay["r_bottom"]
    pipe = Pos(lay["rx"], lay["ry"], lay["r_bottom"]) * (Cylinder(lay["od"] / 2, length, align=mn) - Cylinder(0.4 * lay["od"], length, align=mn))
    y0 = -W / 2 - BOSS - GAUGE_D / 2
    gauge = Pos(-lay["Li"] / 4, y0, lay["g_low"] - GAUGE_W / 2) * Box(GAUGE_W, GAUGE_D, lay["gauge"] + GAUGE_W, align=mn)
    for z in (lay["g_low"], lay["g_low"] + lay["gauge"]):
        gauge += Pos(-lay["Li"] / 4, -W / 2 - BOSS / 2, z) * Box(GAUGE_D, BOSS, GAUGE_D)
    return Compound(children=[body, cover, filt, breather, pipe, gauge])


def bbox(v: Values):
    lay = layout(v)
    top = max(lay["top"] + lay["b"]["B"], lay["top"] + 3 * lay["od"])
    return lay["L"] + lay["f"]["L2"], lay["W"] + BOSS + GAUGE_D, top


def part_checks(v: Values) -> list[tuple[str, bool, str]]:
    lay = layout(v)
    vol, zb, D = oil_volume_l(lay), lay["zb"], lay["pipe_d"]
    f = lay["f"]
    wall_gap = min(-lay["t"] / 2 - lay["f_tip"], lay["Wi"] / 2 - f["D"] / 2)
    lvl = zb + lay["level"]
    return [
        ("volume_target", vol >= lay["capacity"], f"{vol:.1f} L below the oil level {lay['level']:.0f} mm for JB/T 7938 nominal {lay['capacity']:g} L"),
        ("suction_clearance", lay["fz"] - f["D"] / 2 - zb >= 2 * D - 1e-9 and wall_gap >= 3 * D and lay["fz"] + f["D"] / 2 < lvl,
         f"{f['designation']} through the end wall: body {lay['fz'] - f['D'] / 2 - zb:.0f} mm above the bottom (>= 2D = {2 * D:g}), tip {wall_gap:.0f} mm from the baffle and side walls (>= 3D = {3 * D:g}), submerged"),
        ("return_clearance", lay["r_bottom"] - zb >= 3 * lay["od"] - 1e-9 and lay["r_bottom"] < lvl,
         f"return pipe OD {lay['od']:g} ends {lay['r_bottom'] - zb:.0f} mm above the bottom (>= 3D) and below the oil"),
        ("baffle_separates", lay["f_tip"] < -lay["t"] / 2 and lay["rx"] - lay["od"] / 2 > lay["t"] / 2 and lay["baffle"] < lay["level"],
         f"baffle {lay['baffle']:g} mm high under the oil level between suction (x < 0) and return (x > 0)"),
        ("breather_above_oil", lay["b_bottom"] > lvl, f"{lay['b']['designation']} basket bottom {lay['b_bottom'] - zb:.0f} mm above the bottom, oil at {lay['level']:.0f}"),
        ("level_visible", lay["g_low"] < lvl < lay["g_low"] + lay["gauge"], f"gauge spans {lay['g_low'] - zb:.0f}..{lay['g_low'] + lay['gauge'] - zb:.0f} mm, oil at {lay['level']:.0f}"),
        ("floor_clearance", lay["leg"] >= MIN_LEG, f"bottom {lay['leg']:g} mm above the floor (>= 150, GB/T 3766)"),
    ]


def specs(P, M):
    return {"hydraulic_tank": M("Rectangular hydraulic tank with baffle, TF suction filter, EF breather, return pipe and level gauge", [
        P("capacity_l", "公称容量 JB/T 7938", "L", required=True),
        P("length_mm", "外形长（用户尺寸）", required=True), P("width_mm", "外形宽（用户尺寸）", required=True), P("height_mm", "箱体高（用户尺寸）", required=True),
        P("wall_mm", "壁厚（用户尺寸）", required=True), P("baffle_height_mm", "隔板高（用户尺寸）", required=True),
        P("suction_filter", "吸油过滤器 TF 型号", None, "str", required=True), P("breather", "空气滤清器 EF 型号", None, "str", required=True),
        P("return_pipe_od_mm", "回油管外径 GB/T 2351", required=True), P("level_gauge_length_mm", "液位计中心距（用户尺寸）", required=True),
        P("leg_height_mm", "箱底离地高", default=MIN_LEG), P("oil_level_mm", "油面高度（默认内高 0.8）")],
        frames, generate, bbox,
        "floor; mount (cover top for a pump/motor plate); suction_outlet (filter outlet axis); return_inlet (top of the return pipe). "
        "Solids: body with baffle and legs, cover, filter, breather, return pipe, level gauge.",
        conflicts=conflicts, looked_up=looked_up)}
