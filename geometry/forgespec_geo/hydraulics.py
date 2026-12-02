"""Light tie-rod hydraulic cylinders from handbook tables 21-6-94 (SD basic) and 21-6-98 (CA single
eye), with GB/T 2349 strokes, GB/T 2878.1 metric ports and GB/T 3452.3 O-ring glands.

Axis Z, z = 0 at the rear face of the cap end; the head (rod end) faces +Z. Retracted, the rod
shoulder sits at ZJ + stroke; extension_mm moves the piston and rod together.

User dimensions (the tables do not give them): tube wall, head and cap-end thicknesses. The piston
width follows as HL - head - cap end, so the piston stops on the head at exactly the stroke.
Simplified, labelled: plain bores for threads (no thread form), tie rods flush at the head without
nuts, tube butting on the caps without spigots, no cushions, guide rings, wipers or throttle valves.
Engineering assumptions: 0.1 mm radial running clearance of piston and rod, tie-rod holes DD + 1,
and each port fed by a radial drilling (d3, narrowed to fit the annulus as note 2 of table 21-6-24 allows) meeting an axial drilling midway between rod and bore.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library, seals
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
SERIES, BORES, STROKES, PORTS = "Tie-rod hydraulic cylinder", "GB/T 2348", "GB/T 2349", "GB/T 2878.1"
CLEARANCE = 0.1  # radial, engineering assumption
MOUNTINGS = ("SD", "CA")


def _ok(r):
    return r if r and r.get("status") != "unverified" else None


def row(v: Values) -> dict | None:
    return _ok(library.get(SERIES, f"{float(v.get('bore_mm') or 0):g}"))


def rod_type(v: Values) -> str | None:
    r, d = row(v), float(v.get("rod_mm") or 0)
    return next((t for t in ("B", "C") if r and r[f"MM_{t}"] == d), None)


def port(v: Values) -> dict:
    return library.get(PORTS, row(v)["EE_02"])


def _d(thread: str) -> float:
    return float(re.match(r"M(\d+(?:\.\d+)?)", thread).group(1))


def _gland(family: str, v: Values) -> dict:
    key = "bore_diameter_mm" if family == "o_ring_piston" else "rod_diameter_mm"
    return seals.gland(family, {key: v["bore_mm"] if family == "o_ring_piston" else v["rod_mm"],
                                "o_ring_section_mm": v["o_ring_section_mm"], "service": "hydraulic"})


def layout(v: Values) -> dict:
    r, p = row(v), port(v)
    stroke, head, cap = float(v["stroke_mm"]), float(v["head_cap_mm"]), float(v["cap_end_mm"])
    ext = float(v.get("extension_mm") or 0)
    t = rod_type(v)
    length = r["HL"] + stroke
    piston = r["HL"] - head - cap
    bore, rod = float(v["bore_mm"]), float(v["rod_mm"])
    return {"r": r, "port": p, "stroke": stroke, "head": head, "cap": cap, "ext": ext, "length": length, "piston": piston,
            "bore": bore, "rod": rod, "tube_od": bore + 2 * float(v["tube_wall_mm"]), "tie": _d(r["DD"]),
            "kk": _d(r[f"KK_{t}"]), "A": r[f"A_{t}"], "shoulder": r["ZJ"] + stroke + ext, "z_piston": cap + ext,
            "z_cap_port": r["PL"], "z_head_port": length - r["FP"], "z_rod_groove": length - r["FP"] / 2,
            "passage_r": (rod / 2 + CLEARANCE + bore / 2) / 2, "eye": v.get("mounting") == "CA",
            # Note 2 of table 21-6-24: d3 is a reference size and the connecting drilling may differ; it is
            # narrowed to leave 0.5 mm each side of the annulus between rod bore and cylinder bore.
            "feed": min(p["d3"], bore / 2 - rod / 2 - CLEARANCE - 1)}


def _options(values, current, label=lambda x: f"{x:g}"):
    ranked = sorted(values, key=lambda x: abs(x - current))
    return [(label(x), f"{x:g}", i == 0) for i, x in enumerate(ranked[:4])]


def conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("bore_mm") is None:
        return []
    bores = [r["bore"] for r in library.rows(SERIES) if _ok(r)]
    r = row(v)
    if r is None:
        printed = library.get(SERIES, f"{float(v['bore_mm']):g}")
        why = ("该缸径行在表 21-6-94 中拉杆螺纹 DD 印为 M20×1.25，与相邻缸径不一致，标为未核实，不使用"
               if printed else "缸径不在手册拉杆式液压缸表 21-6-94（32~250）中")
        return [("bore_mm", why, _options(bores, float(v["bore_mm"])))]
    out = []
    if v.get("rod_mm") is not None and rod_type(v) is None:
        rods = [(f"{r[f'MM_{t}']:g} ({t} 型杆)", f"{r[f'MM_{t}']:g}", t == "B") for t in ("B", "C") if r[f"MM_{t}"]]
        out.append(("rod_mm", f"缸径 {r['bore']:g} 的拉杆缸只有 B/C 型杆径，不替换为相近杆径", rods))
    if v.get("stroke_mm") is not None:
        s = float(v["stroke_mm"])
        strokes = [x["value"] for x in library.rows(STROKES)]
        if s <= 0 or (s <= 4000 and s not in strokes):
            out.append(("stroke_mm", "行程不在 GB/T 2349 系列（表 21-1-5~7）中", _options(strokes, s)))
        if v.get("extension_mm") is not None and not 0 <= float(v["extension_mm"]) <= s:
            out.append(("extension_mm", "活塞杆伸出量须在 0 与行程之间", []))
    p, dd = port(v), _d(r["DD"])
    if v.get("tube_wall_mm") is not None:
        wall = float(v["tube_wall_mm"])
        limit = r["TG"] / math.sqrt(2) - dd / 2 - r["bore"] / 2
        if not 0 < wall < limit:
            out.append(("tube_wall_mm", f"缸筒壁厚须大于 0 且小于 {limit:.1f} mm，否则碰拉杆", []))
    if v.get("cap_end_mm") is not None and float(v["cap_end_mm"]) < r["PL"] + p["d2_narrow"] / 2:
        out.append(("cap_end_mm", f"后端盖厚度须容纳 PL={r['PL']:g} 处的 {p['designation']} 油口凸台（≥ {r['PL'] + p['d2_narrow'] / 2:g} mm）", []))
    if v.get("head_cap_mm") is not None and float(v["head_cap_mm"]) < r["FP"] + p["d2_narrow"] / 2:
        out.append(("head_cap_mm", f"前端盖厚度须容纳 FP={r['FP']:g} 处的 {p['designation']} 油口凸台（≥ {r['FP'] + p['d2_narrow'] / 2:g} mm）", []))
    if v.get("o_ring_section_mm") is not None and seals.groove_row(v) is None:
        out.append(("o_ring_section_mm", "O 形圈截面不在 GB/T 3452.1 系列中", seals.section_options(v)))
    if None not in (v.get("head_cap_mm"), v.get("cap_end_mm"), v.get("o_ring_section_mm")) and seals.groove_row(v):
        piston = r["HL"] - float(v["head_cap_mm"]) - float(v["cap_end_mm"])
        b = seals.groove_row(v)["b"]
        if piston < 2 * b:
            out.append(("head_cap_mm", f"HL={r['HL']:g} 减两端盖后活塞宽 {piston:g} mm，小于两倍沟槽宽 {2 * b:g} mm", []))
    return out


def looked_up(v: Values) -> list[tuple]:
    r = row(v)
    if r is None or rod_type(v) is None:
        return []
    t = rod_type(v)
    src = f"handbook table 21-6-94, bore {r['bore']:g}"
    out = [("rod_type", "杆型", t, None, src), ("rod_thread", "杆端螺纹 KK", r[f"KK_{t}"], None, src),
           ("rod_thread_length_mm", "杆端螺纹长 A", r[f"A_{t}"], "mm", src), ("tie_rod_thread", "拉杆螺纹 DD", r["DD"], None, src),
           ("cap_square_mm", "端盖方 E", r["E"], "mm", src), ("tie_rod_pitch_mm", "拉杆孔距 TG", r["TG"], "mm", src),
           ("port_thread", "油口 EE", r["EE_02"], None, src + "; port geometry GB/T 2878.1 table 21-6-24")]
    if v.get("stroke_mm") is not None:
        s = float(v["stroke_mm"])
        out.append(("retracted_length_mm", "缩回时杆肩至后端面 ZJ+行程", r["ZJ"] + s, "mm", src))
        if v.get("mounting") == "CA":
            out += [("pin_bore_mm", "耳环销孔 CD (H9)", r["CD"], "mm", "table 21-6-98"),
                    ("pin_to_shoulder_mm", "销孔中心至杆肩 XD+行程", r["XD"] + s, "mm", "table 21-6-98")]
    if v.get("head_cap_mm") is not None and v.get("cap_end_mm") is not None:
        out.append(("piston_width_mm", "活塞宽", r["HL"] - float(v["head_cap_mm"]) - float(v["cap_end_mm"]), "mm", "HL - head cap - cap end"))
    if v.get("o_ring_section_mm") and seals.groove_row(v):
        for side, fam in (("piston", "o_ring_piston"), ("rod", "o_ring_rod_gland")):
            x = _gland(fam, v)
            rule = f"GB/T 3452.3 d2 {x['d2']:g}, hydraulic"
            out += [(f"{side}_groove_depth_mm", f"{side} 沟槽深 t", x["t"], "mm", rule), (f"{side}_groove_width_mm", f"{side} 沟槽宽 b", x["b"], "mm", rule),
                    (f"{side}_groove_diameter_mm", f"{side} 沟槽底径", round(x["groove_d"], 3), "mm", rule)]
            if x["ring"]:
                out.append((f"{side}_o_ring", f"{side} O 形圈", x["ring"]["designation"], None, "GB/T 3452.1, selection rule in seals.py"))
    return out


def gland_values(v: Values, interface: str) -> dict | None:
    """The groove a seal check reads for an O-ring mated to piston_groove or rod_groove."""
    side = {"piston_groove": "piston", "rod_groove": "rod"}.get(interface)
    if side is None:
        return None
    return {"o_ring_section_mm": v.get("o_ring_section_mm"), "groove_depth_mm": v.get(f"{side}_groove_depth_mm"),
            "groove_diameter_mm": v.get(f"{side}_groove_diameter_mm"), "rod_diameter_mm": v.get("rod_mm"),
            "family": "o_ring_piston" if side == "piston" else "o_ring_rod_gland"}


def frames(v: Values):
    L = layout(v)
    r, pg = L["r"], L["z_piston"] + L["piston"] / 2
    out = {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
           "rod_end": ("axis", [Frame((0, 0, L["shoulder"]), UP, PX)]),
           "head_face": ("plane", [Frame((0, 0, L["length"]), UP, PX)]),
           "rear_face": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
           "piston_groove": ("axis", [Frame((0, 0, pg), UP, PX)]),
           "rod_groove": ("axis", [Frame((0, 0, L["z_rod_groove"]), UP, PX)]),
           "cap_port": ("axis", [Frame((0, r["E"] / 2, L["z_cap_port"]), (0, 1, 0), PX)]),
           "head_port": ("axis", [Frame((0, r["E"] / 2, L["z_head_port"]), (0, 1, 0), PX)])}
    if L["eye"]:
        out["pivot"] = ("axis", [Frame((0, 0, -r["FL"]), PX, UP)])
    return out


def _cap(L: dict, z0: float, thick: float, z_port: float, rod_bore: float | None, groove: dict | None):
    from build123d import Align, Box, Cylinder, Pos, Rot

    r, p = L["r"], L["port"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    shape = Pos(0, 0, z0) * Box(r["E"], r["E"], thick, align=mn)
    for sx in (-1, 1):
        for sy in (-1, 1):
            shape -= Pos(sx * r["TG"] / 2, sy * r["TG"] / 2, z0) * Cylinder((L["tie"] + 1) / 2, thick, align=mn)
    if rod_bore:
        shape -= Pos(0, 0, z0) * Cylinder(rod_bore / 2, thick, align=mn)
    if groove:
        shape -= Pos(0, 0, L["z_rod_groove"] - groove["b"] / 2) * Cylinder(groove["groove_d"] / 2, groove["b"], align=mn)
    # Port: plain bore of the thread diameter to L2, then a d3 drilling to the axial passage.
    y_face, pr = r["E"] / 2, L["passage_r"]
    radial = Rot(-90, 0, 0)
    shape -= Pos(0, y_face - p["L2"], z_port) * radial * Cylinder(p["d1"] / 2, p["L2"], align=mn)
    shape -= Pos(0, pr, z_port) * radial * Cylinder(L["feed"] / 2, y_face - pr, align=mn)
    inner = z0 if z0 > 0 else z0 + thick
    lo, hi = sorted((z_port, inner))
    return shape - Pos(0, pr, lo) * Cylinder(L["feed"] / 2, hi - lo, align=mn)


def generate(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos, Rot

    L = layout(v)
    r = L["r"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    cap = _cap(L, 0, L["cap"], L["z_cap_port"], None, None)
    if L["eye"]:
        # CA single eye: EW wide (X), 2 MR across (Y), its end radius MR round the pin centre at -FL.
        eye = Pos(0, 0, -r["FL"]) * Box(r["EW"], 2 * r["MR"], r["FL"], align=mn)
        eye += Pos(0, 0, -r["FL"]) * Rot(0, 90, 0) * Cylinder(r["MR"], r["EW"])
        eye -= Pos(0, 0, -r["FL"]) * Rot(0, 90, 0) * Cylinder(r["CD"] / 2, r["EW"])
        cap += eye
    head = _cap(L, L["length"] - L["head"], L["head"], L["z_head_port"], L["rod"] + 2 * CLEARANCE, _gland("o_ring_rod_gland", v))
    tube_len = L["length"] - L["head"] - L["cap"]
    tube = Pos(0, 0, L["cap"]) * (Cylinder(L["tube_od"] / 2, tube_len, align=mn) - Cylinder(L["bore"] / 2, tube_len, align=mn))
    pg = _gland("o_ring_piston", v)
    piston = Pos(0, 0, L["z_piston"]) * Cylinder(L["bore"] / 2 - CLEARANCE, L["piston"], align=mn)
    piston -= Pos(0, 0, L["z_piston"] + (L["piston"] - pg["b"]) / 2) * (
        Cylinder(L["bore"] / 2, pg["b"], align=mn) - Cylinder(pg["groove_d"] / 2, pg["b"], align=mn))
    z_rod = L["z_piston"] + L["piston"]
    rod = Pos(0, 0, z_rod) * Cylinder(L["rod"] / 2, L["shoulder"] - z_rod, align=mn)
    rod += Pos(0, 0, L["shoulder"]) * Cylinder(L["kk"] / 2, L["A"], align=mn)
    ties = [Pos(sx * r["TG"] / 2, sy * r["TG"] / 2, -r["BB"]) * Cylinder(L["tie"] / 2, L["length"] + r["BB"], align=mn)
            for sx in (-1, 1) for sy in (-1, 1)]
    return Compound(children=[cap, tube, head, piston, rod, *ties])


def bbox(v: Values):
    L = layout(v)
    r = L["r"]
    rear = max(r["BB"], r["FL"] + r["MR"]) if L["eye"] else r["BB"]
    return r["E"], r["E"], rear + L["shoulder"] + L["A"]


def part_checks(v: Values) -> list[tuple[str, bool, str]]:
    L = layout(v)
    r, p = L["r"], L["port"]
    out = []
    pg, rg = _gland("o_ring_piston", v), _gland("o_ring_rod_gland", v)
    found = pg["ring"] is not None and rg["ring"] is not None
    out.append(("seal_groove_from_standard", found,
                f"GB/T 3452.3 d2 {pg['d2']:g}: piston groove {pg['groove_d']:g} x {pg['b']:g} ({pg['ring']['designation'] if pg['ring'] else 'no ring'}), "
                f"rod groove {rg['groove_d']:g} x {rg['b']:g} ({rg['ring']['designation'] if rg['ring'] else 'no ring'})"))
    chamber = L["length"] - L["head"] - L["cap"]
    reach = abs(chamber - L["piston"] - L["stroke"]) < 1e-6 and 0 <= L["ext"] <= L["stroke"]
    out.append(("stroke_reachable", reach, f"chamber {chamber:g} - piston {L['piston']:g} = stroke {L['stroke']:g}; extension {L['ext']:g}"))
    pr = L["passage_r"]
    f = L["feed"]
    open_ = f > 0 and pr + f / 2 < L["bore"] / 2 and pr - f / 2 > L["rod"] / 2 + CLEARANCE and L["z_head_port"] + f / 2 < L["z_rod_groove"] - rg["b"] / 2
    out.append(("ports_open", open_, f"{p['designation']} ports fed by Ø{f:g} drillings (d3 {p['d3']:g} reference) at radius {pr:g} between rod bore and cylinder bore, behind the rod gland"))
    ties = r["TG"] / math.sqrt(2) - L["tie"] / 2 > L["tube_od"] / 2
    out.append(("tie_rods_clear", ties, f"tube OD {L['tube_od']:g} inside tie rods {r['DD']} on TG {r['TG']:g}"))
    return out


def specs(P, M):
    req = True
    return {"hydraulic_cylinder": M("Light tie-rod hydraulic cylinder (handbook tables 21-6-94/98)", [
        P("bore_mm", "缸径", required=req), P("rod_mm", "杆径（B/C 型）", required=req), P("stroke_mm", "行程（GB/T 2349）", required=req),
        P("mounting", "安装方式", None, "str", default="SD", choices=MOUNTINGS),
        P("tube_wall_mm", "缸筒壁厚（用户尺寸）", required=req), P("head_cap_mm", "前端盖厚（用户尺寸）", required=req),
        P("cap_end_mm", "后端盖厚（用户尺寸）", required=req),
        P("o_ring_section_mm", "O 形圈截面 d2", required=req, options=seals.section_options),
        P("extension_mm", "当前伸出量", default=0)],
        frames, generate, bbox,
        "axis (Z, rear face at 0); rod_end (rod shoulder, moves with extension_mm); pivot (CA eye pin, X axis); head_face, rear_face; "
        "piston_groove / rod_groove (mate GB/T 3452.1 O-rings coaxial: seal check); cap_port / head_port (GB/T 2878.1 metric ports on +Y). "
        "Plain thread bores, flush tie rods without nuts, no cushions, guide rings or wipers.",
        conflicts=conflicts, looked_up=looked_up)}
