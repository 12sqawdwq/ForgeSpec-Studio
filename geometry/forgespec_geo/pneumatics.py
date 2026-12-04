"""ISO 15552 pneumatic cylinders (handbook vol. 5 tables 23-4-96/97/98) and vacuum grippers with the
standard round cups of page 1648.

Cylinder axes: Z along the rod, z = 0 on the rear cap face, the front cap face at L2 (= l8) + stroke;
retracted, the rod shoulder sits at ZJ + stroke and extension_mm moves piston and rod together.
Ports EE (GB/T 7307 G threads, table 6-1-28) on +Y at PL from each cap face; the four RT mounting
threads per cap face on the TG square, BG deep. MF1 puts the flange in front of the front cap, MF2
behind the rear cap; its UF length runs along X, so the frame holes sit at (+-TF/2, +-R/2).

Table values: bore, rod MM, AM, B, BG, E, EE, KK, L2, PL, RT, TG, VA, VD, WH and ZJ from table
23-4-97 (bores 32..125, the only ones with a rod diameter); D, FB, MF, R, TF, W and ZF from table
23-4-96; the flange's actual width E and length UF from table 23-4-98. GB/T 2349 strokes.
User dimensions, or the default below: cap thicknesses. Engineering assumptions, labelled: cap
default max(BG, PL + d/2) + 2 mm so the mounting threads and port fit; 0.1 mm radial running
clearance; each port fed by an axial drilling midway between rod and bore, its diameter the G minor
diameter narrowed to leave 0.5 mm each side (as in hydraulics.py). Simplified, labelled: the profile
barrel is a square tube of the body E; caps are solid square blocks; plain bores for threads;
internal tie rods, sensor slots, cushions, wrench flats, lip seals and flange screws are not modelled.
"""

from __future__ import annotations

import math
from typing import Any

from . import library, seals
from . import standards as S
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
ISO, PROFILE, PIPE, STROKES, CUPS = "ISO 15552", "ISO 15552 profile cylinder", "GB/T 7307", "GB/T 2349", "Vacuum cup"
NUT, WASHER = "GB/T 6170", "GB/T 97.1"
CLEARANCE = 0.1  # radial, engineering assumption
CAP_MARGIN = 2.0  # engineering assumption for the default cap thickness
MOUNTINGS = ("MF1", "MF2", "none")
FRAME_BOLTS = ("M5", "M6", "M8", "M10", "M12", "M14", "M16", "M20", "M24")


def _ok(r):
    return r if r and r.get("status") != "unverified" else None


def rows(v: Values) -> tuple[dict, dict] | None:
    key = f"{float(v.get('bore_mm') or 0):g}"
    p, i = _ok(library.get(PROFILE, key)), _ok(library.get(ISO, key))
    return (p, i) if p and i else None


def _thread_d(thread: str) -> float:
    return float(S.thread(thread.split("x")[0])["d"]) if thread.startswith("M") else 0.0


def port(p: dict) -> dict:
    return library.get(PIPE, p["EE"])


def cap_min(v: Values) -> float:
    p, _ = rows(v)
    return max(p["BG"], p["PL"] + port(p)["d"] / 2)


def _cap(v: Values, key: str) -> float:
    return float(v[key]) if v.get(key) is not None else math.ceil(cap_min(v) + CAP_MARGIN)


def frame_bolt(fb: float) -> str:
    """The largest bolt whose ISO 273 medium clearance hole fits the printed FB hole."""
    return [s for s in FRAME_BOLTS if (S.clearance_hole(s) or 1e9) <= fb][-1]


def layout(v: Values) -> dict:
    p, i = rows(v)
    stroke, ext = float(v["stroke_mm"]), float(v.get("extension_mm") or 0)
    head, cap = _cap(v, "head_cap_mm"), _cap(v, "cap_end_mm")
    length = p["L2"] + stroke
    bore, rod = float(v["bore_mm"]), float(p["MM"])
    g = port(p)
    mount = v.get("mounting") or "none"
    return {"p": p, "i": i, "g": g, "stroke": stroke, "ext": ext, "head": head, "cap": cap, "length": length, "bore": bore, "rod": rod,
            "piston": p["L2"] - head - cap, "z_piston": cap + ext, "shoulder": p["ZJ"] + stroke + ext, "kk": _thread_d(p["KK"]),
            "z_cap_port": p["PL"], "z_head_port": length - p["PL"], "z_rod_groove": length - p["PL"] / 2, "mount": mount,
            "passage_r": (rod / 2 + CLEARANCE + bore / 2) / 2, "feed": min(g["d1"], bore / 2 - rod / 2 - CLEARANCE - 1),
            "flange_z": length if mount == "MF1" else -i["MF"] if mount == "MF2" else None}


def _options(values, current):
    ranked = sorted(values, key=lambda x: abs(x - current))
    return [(f"{x:g}", f"{x:g}", n == 0) for n, x in enumerate(ranked[:4])]


def conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("bore_mm") is None:
        return []
    bores = [r["bore"] for r in library.rows(PROFILE) if _ok(r) and _ok(library.get(ISO, r["designation"]))]
    if rows(v) is None:
        iso = library.get(ISO, f"{float(v['bore_mm']):g}")
        why = ("表 23-4-96 有该缸径，但手册只在表 23-4-97（φ32~125）给出活塞杆径 MM 和油口 EE，不借用其他系列的值"
               if iso else "缸径不在 ISO 15552 表 23-4-96/97 中")
        return [("bore_mm", why, _options(bores, float(v["bore_mm"])))]
    p, i = rows(v)
    out = []
    if v.get("rod_mm") is not None and float(v["rod_mm"]) != p["MM"]:
        out.append(("rod_mm", f"缸径 {p['bore']:g} 的 ISO 15552 气缸活塞杆为 Φ{p['MM']:g}（表 23-4-97），不替换为其他杆径", [(f"{p['MM']:g}", f"{p['MM']:g}", True)]))
    if v.get("stroke_mm") is not None:
        s = float(v["stroke_mm"])
        strokes = [x["value"] for x in library.rows(STROKES)]
        if s <= 0 or (s <= 4000 and s not in strokes):
            out.append(("stroke_mm", "行程不在 GB/T 2349 系列（表 21-1-5~7）中", _options(strokes, s)))
        if v.get("extension_mm") is not None and not 0 <= float(v["extension_mm"]) <= s:
            out.append(("extension_mm", "活塞杆伸出量须在 0 与行程之间", []))
    need = cap_min(v)
    for key, name in (("head_cap_mm", "前端盖"), ("cap_end_mm", "后端盖")):
        if v.get(key) is not None and float(v[key]) < need:
            out.append((key, f"{name}厚度须容纳 BG={p['BG']:g} 的安装螺纹和 PL={p['PL']:g} 处的 {p['EE']} 气口（≥ {need:g} mm）", []))
    if v.get("o_ring_section_mm") is not None and seals.groove_row(v) is None:
        out.append(("o_ring_section_mm", "O 形圈截面不在 GB/T 3452.1 系列中", seals.section_options(v)))
    piston = p["L2"] - _cap(v, "head_cap_mm") - _cap(v, "cap_end_mm")
    b = seals.groove_row(v)["b_pneumatic"] if v.get("o_ring_section_mm") and seals.groove_row(v) else 0
    if piston <= max(2 * b, 0):
        out.append(("head_cap_mm", f"L2={p['L2']:g} 减两端盖后活塞宽 {piston:g} mm，须大于 {max(2 * b, 0):g} mm", []))
    return out


def _gland(family: str, v: Values) -> dict:
    p, _ = rows(v)
    key, d = ("bore_diameter_mm", v["bore_mm"]) if family == "o_ring_piston" else ("rod_diameter_mm", p["MM"])
    return seals.gland(family, {key: d, "o_ring_section_mm": v["o_ring_section_mm"], "service": "pneumatic"})


def looked_up(v: Values) -> list[tuple]:
    if rows(v) is None:
        return []
    p, i = rows(v)
    src, fsrc = f"handbook table 23-4-97, bore {p['bore']:g}", f"handbook tables 23-4-96/98, bore {p['bore']:g}"
    out = [("rod_mm", "活塞杆径 MM", p["MM"], "mm", src), ("rod_thread", "杆端螺纹 KK", p["KK"], None, src), ("rod_thread_length_mm", "杆端螺纹长 AM", p["AM"], "mm", src),
           ("port_thread", "气口 EE", p["EE"], None, src + "; G thread GB/T 7307 table 6-1-28"), ("body_square_mm", "缸体方 E", p["E"], "mm", src),
           ("mount_thread", "安装螺纹 RT", p["RT"], None, src), ("mount_thread_pitch_mm", "安装螺纹方距 TG", p["TG"], "mm", src),
           ("mount_thread_depth_mm", "安装螺纹深 BG", p["BG"], "mm", src), ("spigot_mm", "前止口 B (d11)", p["B"], "mm", src)]
    if v.get("stroke_mm") is not None:
        out.append(("retracted_length_mm", "缩回时杆肩至后端面 ZJ+行程", p["ZJ"] + float(v["stroke_mm"]), "mm", src))
    if v.get("mounting") in ("MF1", "MF2"):
        out += [("flange_thickness_mm", "法兰厚 MF", i["MF"], "mm", fsrc), ("flange_hole_mm", "法兰安装孔 FB (H13)", i["FB"], "mm", fsrc),
                ("flange_hole_pitch_mm", "安装孔距 TF × R", f"{i['TF']:g} x {i['R']:g}", None, fsrc),
                ("flange_size_mm", "法兰外形 UF × E", f"{p['flange_UF']:g} x {p['flange_E']:g}", None, "handbook table 23-4-98"),
                ("frame_bolt", "法兰安装螺栓", frame_bolt(i["FB"]), None, "largest bolt whose ISO 273 medium hole fits FB")]
        if v.get("mounting") == "MF1":
            out.append(("flange_face_to_shoulder_mm", "法兰前面至杆肩 W", i["W"], "mm", fsrc))
        elif v.get("stroke_mm") is not None:
            out.append(("shoulder_to_flange_face_mm", "杆肩至后法兰面 ZF+行程", i["ZF"] + float(v["stroke_mm"]), "mm", fsrc))
    out += [("head_cap_mm", "前端盖厚", _cap(v, "head_cap_mm"), "mm", "user value or max(BG, PL + d/2) + 2 mm (assumption)"),
            ("cap_end_mm", "后端盖厚", _cap(v, "cap_end_mm"), "mm", "user value or max(BG, PL + d/2) + 2 mm (assumption)"),
            ("piston_width_mm", "活塞宽", p["L2"] - _cap(v, "head_cap_mm") - _cap(v, "cap_end_mm"), "mm", "L2 - head cap - cap end")]
    if v.get("o_ring_section_mm") and seals.groove_row(v):
        for side, fam in (("piston", "o_ring_piston"), ("rod", "o_ring_rod_gland")):
            x = _gland(fam, v)
            rule = f"GB/T 3452.3 d2 {x['d2']:g}, pneumatic"
            out += [(f"{side}_groove_depth_mm", f"{side} 沟槽深 t", x["t"], "mm", rule), (f"{side}_groove_width_mm", f"{side} 沟槽宽 b", x["b"], "mm", rule),
                    (f"{side}_groove_diameter_mm", f"{side} 沟槽底径", round(x["groove_d"], 3), "mm", rule)]
            if x["ring"]:
                out.append((f"{side}_o_ring", f"{side} O 形圈", x["ring"]["designation"], None, "GB/T 3452.1, selection rule in seals.py"))
    return out


def gland_values(v: Values, interface: str) -> dict | None:
    side = {"piston_groove": "piston", "rod_groove": "rod"}.get(interface)
    if side is None:
        return None
    return {"o_ring_section_mm": v.get("o_ring_section_mm"), "groove_depth_mm": v.get(f"{side}_groove_depth_mm"),
            "groove_diameter_mm": v.get(f"{side}_groove_diameter_mm"), "rod_diameter_mm": rows(v)[0]["MM"],
            "family": "o_ring_piston" if side == "piston" else "o_ring_rod_gland"}


def holes(v: Values):
    from .engine import HoleSet

    L = layout(v)
    if L["flange_z"] is None:
        return {}
    # Bolt heads on the cylinder side: entry on the flange face next to the cap, into the frame.
    i, (z, d) = L["i"], (L["length"], UP) if L["mount"] == "MF1" else (0.0, DOWN)
    pts = [((sx * i["TF"] / 2, sy * i["R"] / 2, z), d) for sx in (-1, 1) for sy in (-1, 1)]
    return {"frame_holes": HoleSet(pts, i["MF"], frame_bolt(i["FB"]), "clearance", i["FB"])}


def frames(v: Values):
    from .engine import hole_frames_of

    L = layout(v)
    p = L["p"]
    pg = L["z_piston"] + L["piston"] / 2
    out = {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
           "rod_end": ("axis", [Frame((0, 0, L["shoulder"]), UP, PX)]),
           "front_face": ("plane", [Frame((0, 0, L["length"]), UP, PX)]),
           "rear_face": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
           "piston_groove": ("axis", [Frame((0, 0, pg), UP, PX)]),
           "rod_groove": ("axis", [Frame((0, 0, L["z_rod_groove"]), UP, PX)]),
           "cap_port": ("axis", [Frame((0, p["E"] / 2, L["z_cap_port"]), (0, 1, 0), PX)]),
           "head_port": ("axis", [Frame((0, p["E"] / 2, L["z_head_port"]), (0, 1, 0), PX)])}
    if L["mount"] == "MF1":
        out["mount"] = ("plane", [Frame((0, 0, L["length"] + L["i"]["MF"]), UP, PX)])
    elif L["mount"] == "MF2":
        out["mount"] = ("plane", [Frame((0, 0, -L["i"]["MF"]), DOWN, PX)])
    return {**out, **hole_frames_of(holes(v))}


def _cap_block(L: dict, z0: float, thick: float, z_port: float, outer: float, rod_bore: float | None, groove: dict | None):
    """A square cap: RT threads BG deep from its outer face (z = outer), port and feed drilling."""
    from build123d import Align, Box, Cylinder, Pos, Rot

    p, g = L["p"], L["g"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    shape = Pos(0, 0, z0) * Box(p["E"], p["E"], thick, align=mn)
    rt, sgn = _thread_d(p["RT"]), (1 if outer == z0 else -1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            shape -= Pos(sx * p["TG"] / 2, sy * p["TG"] / 2, outer if sgn > 0 else outer - p["BG"]) * Cylinder(rt / 2, p["BG"], align=mn)
    if rod_bore:
        shape -= Pos(0, 0, z0) * Cylinder(rod_bore / 2, thick, align=mn)
    if groove:
        shape -= Pos(0, 0, L["z_rod_groove"] - groove["b"] / 2) * Cylinder(groove["groove_d"] / 2, groove["b"], align=mn)
    y_face, pr = p["E"] / 2, L["passage_r"]
    radial = Rot(-90, 0, 0)
    shape -= Pos(0, pr, z_port) * radial * Cylinder(g["d"] / 2, y_face - pr, align=mn)
    inner = z0 + thick if outer == z0 else z0
    lo, hi = sorted((z_port, inner))
    return shape - Pos(0, pr, lo) * Cylinder(L["feed"] / 2, hi - lo, align=mn)


def generate(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos

    from .engine import drill

    L = layout(v)
    p, i = L["p"], L["i"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    seal = bool(v.get("o_ring_section_mm"))
    cap = _cap_block(L, 0, L["cap"], L["z_cap_port"], 0, None, None)
    cap += Pos(0, 0, -p["VA"]) * Cylinder(p["B"] / 2, p["VA"], align=mn)
    head = _cap_block(L, L["length"] - L["head"], L["head"], L["z_head_port"], L["length"], L["rod"] + 2 * CLEARANCE,
                      _gland("o_ring_rod_gland", v) if seal else None)
    head += Pos(0, 0, L["length"]) * (Cylinder(p["B"] / 2, p["VD"], align=mn) - Cylinder(L["rod"] / 2 + CLEARANCE, p["VD"], align=mn))
    tube_len = L["length"] - L["head"] - L["cap"]
    tube = Pos(0, 0, L["cap"]) * (Box(p["E"], p["E"], tube_len, align=mn) - Cylinder(L["bore"] / 2, tube_len, align=mn))
    piston = Pos(0, 0, L["z_piston"]) * Cylinder(L["bore"] / 2 - CLEARANCE, L["piston"], align=mn)
    if seal:
        pg = _gland("o_ring_piston", v)
        piston -= Pos(0, 0, L["z_piston"] + (L["piston"] - pg["b"]) / 2) * (
            Cylinder(L["bore"] / 2, pg["b"], align=mn) - Cylinder(pg["groove_d"] / 2, pg["b"], align=mn))
    z_rod = L["z_piston"] + L["piston"]
    rod = Pos(0, 0, z_rod) * Cylinder(L["rod"] / 2, L["shoulder"] - z_rod, align=mn)
    rod += Pos(0, 0, L["shoulder"]) * Cylinder(L["kk"] / 2, p["AM"], align=mn)
    parts = [cap, tube, head, piston, rod]
    if L["flange_z"] is not None:
        # UF along X, flange width E along Y; centre hole D over the spigot, screw holes on TG.
        fl = Pos(0, 0, L["flange_z"]) * Box(p["flange_UF"], p["flange_E"], i["MF"], align=mn)
        fl -= Pos(0, 0, L["flange_z"]) * Cylinder(i["D"] / 2, i["MF"], align=mn)
        screw = S.clearance_hole(p["RT"]) / 2
        for sx in (-1, 1):
            for sy in (-1, 1):
                fl -= Pos(sx * p["TG"] / 2, sy * p["TG"] / 2, L["flange_z"]) * Cylinder(screw, i["MF"], align=mn)
        parts.append(drill(fl, holes(v)["frame_holes"]))
    return Compound(children=parts)


def bbox(v: Values):
    L = layout(v)
    p, i = L["p"], L["i"]
    rear = i["MF"] if L["mount"] == "MF2" else p["VA"]
    if L["mount"] == "MF2":
        rear = max(rear, p["VA"])
    x = max(p["E"], p["flange_UF"]) if L["flange_z"] is not None else p["E"]
    y = max(p["E"], p["flange_E"]) if L["flange_z"] is not None else p["E"]
    return x, y, rear + L["shoulder"] + p["AM"]


def part_checks(v: Values) -> list[tuple[str, bool, str]]:
    L = layout(v)
    p, i, g = L["p"], L["i"], L["g"]
    out = []
    if L["flange_z"] is not None:
        if L["mount"] == "MF1":
            got, want, name = L["shoulder"] - L["ext"] - (L["length"] + i["MF"]), i["W"], "W (front flange face to rod shoulder)"
        else:
            got, want, name = L["shoulder"] - L["ext"] + i["MF"], i["ZF"] + L["stroke"], "ZF + stroke (rod shoulder to rear flange face)"
        fits = p["flange_UF"] <= i["UF"] and p["flange_E"] <= i["E"] and p["B"] == i["D"] and abs(got - want) < 1e-6
        out.append(("mount_from_standard", fits,
                    f"{L['mount']} flange {p['flange_UF']:g} x {p['flange_E']:g} x MF {i['MF']:g} (UF max {i['UF']:g}, E max {i['E']:g}), "
                    f"4 x Ø{i['FB']:g} frame holes on {i['TF']:g} x {i['R']:g}, centre D {i['D']:g} over spigot B {p['B']:g}; "
                    f"built {name} {got:g} vs table {want:g}"))
    chamber = L["length"] - L["head"] - L["cap"]
    reach = abs(chamber - L["piston"] - L["stroke"]) < 1e-6 and 0 <= L["ext"] <= L["stroke"]
    out.append(("stroke_reachable", reach, f"chamber {chamber:g} - piston {L['piston']:g} = stroke {L['stroke']:g}; extension {L['ext']:g}"))
    pr, f = L["passage_r"], L["feed"]
    open_ = f > 0 and pr + f / 2 < L["bore"] / 2 and pr - f / 2 > L["rod"] / 2 + CLEARANCE
    if v.get("o_ring_section_mm"):
        # The head port and its feed must not break into the rod gland groove: either they stay
        # below the groove along Z, or the groove lies radially inside them.
        rg, zp = _gland("o_ring_rod_gland", v), L["z_head_port"]
        lo, outer = L["z_rod_groove"] - rg["b"] / 2, rg["groove_d"] / 2
        open_ &= (zp + g["d"] / 2 < lo or outer < pr) and (zp < lo or outer < pr - f / 2)
    out.append(("ports_open", open_, f"{p['EE']} ports (Ø{g['d']:g}) fed by Ø{f:g} drillings at radius {pr:g} between rod bore and cylinder bore"))
    if v.get("o_ring_section_mm"):
        pg, rg = _gland("o_ring_piston", v), _gland("o_ring_rod_gland", v)
        found = pg["ring"] is not None and rg["ring"] is not None
        out.append(("seal_groove_from_standard", found,
                    f"GB/T 3452.3 d2 {pg['d2']:g} pneumatic: piston groove {pg['groove_d']:g} x {pg['b']:g}, rod groove {rg['groove_d']:g} x {rg['b']:g}"))
    return out


# ---- vacuum gripper -----------------------------------------------------------------------------
# Axes: X along the plate length, Y across, Z up, z = 0 on the plate's top face. Cups hang below on
# holders whose threaded stud passes the plate in an ISO 273 medium hole and is clamped by a GB/T 97.1
# washer and GB/T 6170 nut on top. Table values (page 1648): cup diameter, effective diameter, M6x1
# connection, volume, breakaway force. The cup cavity is a cylinder of the effective diameter whose
# depth makes the printed cup volume (interpretation, labelled). User dimensions: plate, cup height,
# holder diameter and length, and the holder thread. Layout rule, labelled: cups on a columns x rows grid,
# evenly spaced (pitch = plate length / columns, width / rows) unless pitches are given. Simplified:
# cups are solid frusta from the holder face to the lip; the M6x1 connection is the contact face.
# Holding force (table 23-7-9): case 1 F = m(g + a)S, case 2 F = m(g + a/mu)S, case 3 F = m/mu (g + a)S.

G = 9.81
LOAD_CASES = ("1", "2", "3")


def cup(v: Values) -> dict | None:
    return _ok(library.get(CUPS, f"{float(v.get('cup_diameter_mm') or 0):g}"))


def _grid(v: Values) -> tuple[int, int]:
    n = int(v["cup_count"])
    cols = int(v.get("columns") or (2 if n % 2 == 0 and n > 2 else n))
    return cols, n // cols


def gripper_layout(v: Values) -> dict:
    c = cup(v)
    Lp, Wp, t = (float(v[k]) for k in ("plate_length_mm", "plate_width_mm", "plate_thickness_mm"))
    cols, rws = _grid(v)
    px = float(v.get("pitch_x_mm") or Lp / cols)
    py = float(v.get("pitch_y_mm") or Wp / rws)
    pts = [((ci - (cols - 1) / 2) * px, (ri - (rws - 1) / 2) * py) for ri in range(rws) for ci in range(cols)]
    size = str(v["holder_thread"]).upper()
    th, nut, washer = S.thread(size), _ok(library.get(NUT, size)), _ok(library.get(WASHER, size))
    hd, hl, ch = float(v["holder_diameter_mm"]), float(v["holder_length_mm"]), float(v["cup_height_mm"])
    area = math.pi * c["effective_diameter"] ** 2 / 4
    return {"c": c, "L": Lp, "W": Wp, "t": t, "pts": pts, "size": size, "d": th["d"], "P": th["pitch"], "nut": nut, "washer": washer,
            "hole": S.clearance_hole(size), "hd": hd, "hl": hl, "ch": ch, "cavity": c["volume"] * 1000 / area,
            "stud_top": washer["h"] + nut["m"] + 2 * th["pitch"], "tip": -t - hl - ch, "cols": cols, "rows": rws, "px": px, "py": py}


def holding(v: Values) -> tuple[float, float, str] | None:
    """(required force per cup, printed breakaway force, formula) when a payload is given."""
    if v.get("payload_kg") is None or cup(v) is None:
        return None
    m, a, mu = float(v["payload_kg"]), float(v.get("acceleration_mps2") or 0), float(v.get("friction") or 0.5)
    case = str(v.get("load_case") or "1")
    s = float(v.get("safety_factor") or (2 if case == "3" else 1.5))
    f = {"1": m * (G + a) * s, "2": m * (G + a / mu) * s, "3": m / mu * (G + a) * s}[case]
    rule = {"1": "m(g+a)S", "2": "m(g+a/μ)S", "3": "m/μ(g+a)S"}[case]
    return f / int(v["cup_count"]), cup(v)["force_07"], f"case {case}: F = {rule} = {f:.1f} N over {int(v['cup_count'])} cups, S {s:g}"


def gripper_conflicts(v: Values) -> list[tuple[str, str, list]]:
    out = []
    diams = [r["diameter"] for r in library.rows(CUPS) if _ok(r)]
    if v.get("cup_diameter_mm") is not None and cup(v) is None:
        out.append(("cup_diameter_mm", "吸盘直径不在手册第 1648 页标准圆形吸盘表（Φ20~50）中", _options(diams, float(v["cup_diameter_mm"]))))
    if v.get("holder_thread") is not None:
        size = str(v["holder_thread"]).upper()
        if not (S.thread(size) and _ok(library.get(NUT, size)) and _ok(library.get(WASHER, size)) and S.clearance_hole(size)):
            sizes = [s for s in ("M6", "M8", "M10", "M12", "M16") if _ok(library.get(NUT, s))]
            out.append(("holder_thread", f"吸盘支架螺纹须有 {NUT} 螺母和 {WASHER} 垫圈", [(s, s, s == "M10") for s in sizes]))
    if v.get("cup_count") is not None:
        n = int(v["cup_count"])
        cols = int(v.get("columns") or (2 if n % 2 == 0 and n > 2 else n))
        if n < 1 or cols < 1 or n % cols:
            out.append(("columns", f"{n} 个吸盘不能排成 {cols} 列", []))
    if out or any(v.get(k) is None for k in ("cup_diameter_mm", "cup_count", "plate_length_mm", "plate_width_mm", "plate_thickness_mm",
                                             "holder_thread", "holder_diameter_mm", "holder_length_mm", "cup_height_mm")):
        return out
    L = gripper_layout(v)
    D = L["c"]["diameter"]
    if L["ch"] <= L["cavity"] + 1:
        out.append(("cup_height_mm", f"吸盘高须大于腔深 {L['cavity']:.2f} mm + 1 mm（腔深由表中容积与有效直径求得）", []))
    if L["hd"] >= D:
        out.append(("holder_diameter_mm", f"The tapered cup requires a holder diameter below the {D:g} mm lip diameter.", []))
    if L["hd"] <= L["hole"]:
        out.append(("holder_diameter_mm", f"支架直径须大于 {L['size']} 通孔 Φ{L['hole']:g}，才能压在板下面", []))
    if min(L["px"] if L["cols"] > 1 else 1e9, L["py"] if L["rows"] > 1 else 1e9) < max(D, L["hd"], L["washer"]["d2"]):
        out.append(("pitch_x_mm", f"吸盘间距须不小于吸盘直径 {D:g}、支架和垫圈外径", []))
    xs, ys = [abs(x) for x, _ in L["pts"]], [abs(y) for _, y in L["pts"]]
    if max(xs) + max(D, L["washer"]["d2"]) / 2 > L["L"] / 2 or max(ys) + max(D, L["washer"]["d2"]) / 2 > L["W"] / 2:
        out.append(("plate_length_mm", "吸盘或垫圈超出板边", []))
    return out


def gripper_looked_up(v: Values) -> list[tuple]:
    c = cup(v)
    if c is None:
        return []
    src = "handbook vol. 5 p1648, standard round cups"
    out = [("cup_thread", "吸盘接口", c["thread"], None, src), ("effective_diameter_mm", "有效吸盘直径", c["effective_diameter"], "mm", src),
           ("breakaway_force_n", "-0.7bar 脱离力", c["force_07"], "N", src), ("cup_volume_cm3", "吸盘容积", c["volume"], "cm³", src),
           ("min_workpiece_radius_mm", "工件最小半径 R", c["min_radius"], "mm", src)]
    if v.get("cup_count") is not None:
        out.append(("total_breakaway_force_n", "总脱离力", round(c["force_07"] * int(v["cup_count"]), 1), "N", src))
    if v.get("holder_thread") and _ok(library.get(NUT, str(v["holder_thread"]).upper())):
        size = str(v["holder_thread"]).upper()
        out += [("holder_nut", "支架螺母", f"{NUT} {size}", None, NUT), ("holder_washer", "支架垫圈", f"{WASHER} {size}", None, WASHER),
                ("holder_hole_mm", "板上通孔", S.clearance_hole(size), "mm", "ISO 273 medium")]
    h = holding(v)
    if h:
        out.append(("required_force_per_cup_n", "每个吸盘所需保持力", round(h[0], 1), "N", "table 23-7-9 " + h[2]))
    return out


def gripper_frames(v: Values):
    L = gripper_layout(v)
    return {"mount": ("plane", [Frame((0, 0, 0), UP, PX)]),
            "cup_tips": ("plane", [Frame((0, 0, L["tip"]), DOWN, PX)]),
            "cups": ("axis", [Frame((x, y, L["tip"]), DOWN, PX) for x, y in L["pts"]])}


def gripper_generate(v: Values):
    from build123d import Align, Box, Compound, Cone, Cylinder, Pos, RegularPolygon, extrude

    L = gripper_layout(v)
    c, nut, washer = L["c"], L["nut"], L["washer"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    plate = Pos(0, 0, -L["t"]) * Box(L["L"], L["W"], L["t"], align=mn)
    parts = []
    for x, y in L["pts"]:
        plate -= Pos(x, y, -L["t"]) * Cylinder(L["hole"] / 2, L["t"], align=mn)
        top = -L["t"] - L["hl"]
        holder = Pos(x, y, top) * Cylinder(L["hd"] / 2, L["hl"], align=mn)
        holder += Pos(x, y, -L["t"]) * Cylinder(L["d"] / 2, L["t"] + L["stud_top"], align=mn)
        w = Pos(x, y, 0) * (Cylinder(washer["d2"] / 2, washer["h"], align=mn) - Cylinder(washer["d1"] / 2, washer["h"], align=mn))
        hexagon = Pos(x, y, washer["h"]) * extrude(RegularPolygon(nut["s"] / 2, 6, major_radius=False), nut["m"])
        n = hexagon - Pos(x, y, washer["h"]) * Cylinder(L["d"] / 2, nut["m"], align=mn)
        # Cone puts bottom_radius at -Z: the lip (cup diameter) at the tip, the holder face on top.
        body = Pos(x, y, L["tip"] + L["ch"] / 2) * Cone(c["diameter"] / 2, min(L["hd"], c["diameter"]) / 2, L["ch"])
        body -= Pos(x, y, L["tip"]) * Cylinder(c["effective_diameter"] / 2, L["cavity"], align=mn)
        parts += [holder, w, n, body]
    return Compound(children=[plate, *parts])


def gripper_bbox(v: Values):
    L = gripper_layout(v)
    return L["L"], L["W"], L["stud_top"] - L["tip"]


def gripper_checks(v: Values) -> list[tuple[str, bool, str]]:
    L = gripper_layout(v)
    n = len(L["pts"])
    out = [("fastener_count", n == int(v["cup_count"]),
            f"{n} holders through {n} Ø{L['hole']:g} holes, each clamped by {WASHER} {L['size']} + {NUT} {L['size']} with 2P past the nut; {int(v['cup_count'])} cups")]
    D = L["c"]["diameter"]
    gaps = [L["px"] - D] if L["cols"] > 1 else []
    gaps += [L["py"] - D] if L["rows"] > 1 else []
    edge = min(L["L"] / 2 - max(abs(x) for x, _ in L["pts"]), L["W"] / 2 - max(abs(y) for _, y in L["pts"])) - D / 2
    out.append(("cups_clear", min(gaps + [edge]) >= 0, f"Ø{D:g} cups on a {L['cols']} x {L['rows']} grid, pitch {L['px']:g} x {L['py']:g}: gap {min(gaps, default=float('inf')):g}, edge {edge:g} mm"))
    h = holding(v)
    if h:
        out.append(("holding_force", h[1] >= h[0], f"table 23-7-9 {h[2]}: {h[0]:.1f} N per cup vs {h[1]:g} N breakaway at -0.7 bar (p1648)"))
    return out


def specs(P, M):
    req = True
    return {
        "pneumatic_cylinder": M("ISO 15552 pneumatic cylinder (handbook tables 23-4-96/97/98)", [
            P("bore_mm", "缸径（32~125）", required=req), P("rod_mm", "活塞杆径 MM"), P("stroke_mm", "行程（GB/T 2349）", required=req),
            P("mounting", "安装方式（MF1 前法兰 / MF2 后法兰）", None, "str", default="none", choices=MOUNTINGS),
            P("head_cap_mm", "前端盖厚（默认 max(BG, PL+d/2)+2）"), P("cap_end_mm", "后端盖厚（默认 max(BG, PL+d/2)+2）"),
            P("o_ring_section_mm", "活塞/杆 O 形圈截面 d2（可选）", options=seals.section_options),
            P("extension_mm", "当前伸出量", default=0)],
            frames, generate, bbox,
            "axis (Z, rear cap face at 0); rod_end (rod shoulder, moves with extension_mm); front_face, rear_face; mount (MF1/MF2 flange face "
            "that bears on the frame); frame_holes (4 x FB clearance holes in the flange); piston_groove / rod_groove (mate GB/T 3452.1 O-rings "
            "when o_ring_section_mm is set); cap_port / head_port (G ports on +Y). Square-tube barrel, plain thread bores, no tie rods, cushions or lip seals.",
            holes=holes, hole_names=("frame_holes",), conflicts=conflicts, looked_up=looked_up),
        "vacuum_gripper": M("Vacuum gripper plate with standard round cups (handbook p1648, table 23-7-9)", [
            P("cup_diameter_mm", "吸盘直径（20/30/40/50）", required=req), P("cup_count", "吸盘数", None, "int", required=req),
            P("columns", "列数（默认偶数为 2 列）", None, "int"), P("plate_length_mm", "板长 X", required=req), P("plate_width_mm", "板宽 Y", required=req),
            P("plate_thickness_mm", "板厚", required=req), P("pitch_x_mm", "X 向间距（默认均分）"), P("pitch_y_mm", "Y 向间距（默认均分）"),
            P("holder_thread", "吸盘支架螺纹", None, "str", required=req), P("holder_diameter_mm", "支架外径（用户尺寸）", required=req),
            P("holder_length_mm", "支架长（板下，用户尺寸）", required=req), P("cup_height_mm", "吸盘高（用户尺寸）", required=req),
            P("payload_kg", "工件质量（可选）", "kg"), P("acceleration_mps2", "加速度", "m/s²", default=0),
            P("load_case", "受力情况（表 23-7-9：1 水平吸垂直动，2 水平吸水平动，3 垂直吸）", None, "str", default="1", choices=LOAD_CASES),
            P("friction", "摩擦因数 μ", None, default=0.5), P("safety_factor", "安全系数 S（默认 1.5，情况 3 为 2）", None)],
            gripper_frames, gripper_generate, gripper_bbox,
            "mount (plate top face, z = 0); cup_tips (plane of the cup lips); cups (one axis per cup at its lip). Holders clamped by washer and nut "
            "on top; cups are solid frusta with a cavity of the effective diameter holding the printed volume.",
            conflicts=gripper_conflicts, looked_up=gripper_looked_up),
    }
