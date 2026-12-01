"""Stud and anchor bolt joints. Every table dimension comes from the standards library: GB/T 897-900
double end studs, GB/T 799 hooked anchor bolts, GB/T 6170 hexagon nuts, GB/T 6172.1 thin nuts,
GB/T 97.1 plain washers, and the handbook's anchor bolt installation rules (tables 1-12-4, 1-12-5,
1-12-8).

Layouts, along +Z: a stud joint's z = 0 is the face of the tapped part, the screw-in end bm below it, the
clamped part from 0 to the clamp thickness, then the washer and nut. An anchor bolt's z = 0 is the top of
the machine base (the washer seat); the base and grout lie below it down to the foundation, the bolt is
cast in below that and ends in its hook. Simplified, labelled: threads are plain cylinders of d; the
GB/T 799 hook is a half torus of the printed bend diameter D with a return leg up to the hook height h.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
STUD, ANCHOR, SITE, NUT, THIN_NUT, WASHER = "GB/T 897", "GB/T 799", "Anchor bolt installation", "GB/T 6170", "GB/T 6172.1", "GB/T 97.1"
STUD_STANDARDS = ("GB/T 897", "GB/T 898", "GB/T 899", "GB/T 900")
# Handbook table 6-1-105 note 5: bm = d steel into steel, (1.25..1.5)d into cast iron, 2d into aluminium alloy.
SCREW_IN = {"steel": ("GB/T 897", 1.0, "钢"), "cast_iron": ("GB/T 898", 1.25, "铸铁"), "aluminum": ("GB/T 900", 2.0, "铝合金")}
MATERIALS = tuple(SCREW_IN)
TAIL_PITCHES = 2  # thread beyond the nut, as for through bolts (analysis._screw_length)
DOUBLE_NUT_TAIL_PITCHES = 3  # bolt end beyond double nuts, within the handbook's 1.5P..5P (table 1-12-5); simplified, labelled


def _ok(standard: str, key: Any) -> dict | None:
    r = library.get(standard, key)
    return r if r and r.get("status") != "unverified" else None


def _size(v: Values) -> str:
    return str(v.get("thread_size") or "").upper().replace(" ", "")


def _nut_parts(size: str, nuts: str = "one") -> tuple[dict, dict, dict | None] | None:
    nut, washer = _ok(NUT, size), _ok(WASHER, size)
    thin = _ok(THIN_NUT, size) if nuts == "two" else None
    return (nut, washer, thin) if nut and washer and (nuts != "two" or thin) else None


def _size_options(standard: str, want: float) -> list[tuple[str, str, bool]]:
    rows = [r for r in library.rows(standard) if r.get("status") != "unverified" and not r.get("avoid") and _nut_parts(r["designation"])]
    rows.sort(key=lambda r: abs(r["d"] - want))
    return [(r["designation"], r["designation"], i == 0) for i, r in enumerate(rows[:3])]


# ---- GB/T 897-900 stud joint --------------------------------------------------------------------

def _stud_standard(v: Values) -> str:
    return str(v.get("standard") or SCREW_IN[str(v.get("screw_in_material") or "steel")][0]).upper().replace("GB/T", "GB/T ").replace("  ", " ")


def stud_row(v: Values) -> dict | None:
    """The stud, nut and washer rows and the chosen length: a stated length, else the shortest table length
    that clamps clamp_thickness_mm with the washer, the nut and 2P beyond it."""
    row = _ok(STUD, _size(v))
    parts = _nut_parts(_size(v))
    std = _stud_standard(v)
    if row is None or parts is None or std not in STUD_STANDARDS or row[f"bm_{std[5:]}"] is None:
        return None
    nut, washer, _ = parts
    stack = washer["h"] + nut["m"] + TAIL_PITCHES * row["pitch"]
    if v.get("length_mm"):
        length = float(v["length_mm"])
        if length not in row["lengths"]:
            return None
    elif v.get("clamp_thickness_mm"):
        length = next((l for l in row["lengths"] if l >= float(v["clamp_thickness_mm"]) + stack - 1e-9), None)
        if length is None:
            return None
    else:
        return None
    b = row["b"][row["lengths"].index(length)]
    clamp = float(v["clamp_thickness_mm"]) if v.get("clamp_thickness_mm") else length - stack
    return {"row": row, "nut": nut, "washer": washer, "standard": std, "bm": row[f"bm_{std[5:]}"], "l": length, "b": b, "clamp": clamp, "stack": stack}


def _stud(v: Values) -> dict:
    x = stud_row(v)
    if x is None:
        raise ValueError(f"{STUD} has no {_stud_standard(v)} stud {_size(v)} x {v.get('length_mm') or '?'} for the stated joint")
    return x


def stud_problems(v: Values, tapped_material: str | None = None, tapped_size: str | None = None) -> list[str]:
    """Self-checks: the screw-in length bm meets the engagement the tapped part's material needs (handbook
    note 5), the tapped hole takes this thread, the stud clamps the part with the washer, the nut and 2P
    beyond it, and the nut end thread b reaches below the washer seat so the nut can tighten."""
    x = _stud(v)
    d, out = x["row"]["d"], []
    mat = tapped_material or str(v.get("screw_in_material") or "steel")
    if mat in SCREW_IN and x["bm"] < SCREW_IN[mat][1] * d - 0.5 - 1e-9:
        out.append(f"bm {x['bm']:g} ({x['standard']}) < {SCREW_IN[mat][1]:g}d = {SCREW_IN[mat][1] * d:g} for {SCREW_IN[mat][2]}")
    if tapped_size and tapped_size.upper() != _size(v):
        out.append(f"tapped hole {tapped_size} does not take a {_size(v)} stud")
    if x["l"] < x["clamp"] + x["stack"] - 1e-9:
        out.append(f"l {x['l']:g} < clamp {x['clamp']:g} + washer {x['washer']['h']:g} + nut {x['nut']['m']:g} + {TAIL_PITCHES}P")
    if x["l"] - x["b"] > x["clamp"] + x["washer"]["h"] + 1e-9:
        out.append(f"thread b {x['b']:g} ends {x['l'] - x['b']:g} above the joint face, above the washer seat {x['clamp'] + x['washer']['h']:g}: the nut cannot tighten")
    return out


def _stud_conflicts(v: Values) -> list[tuple[str, str, list]]:
    size = _size(v)
    if not size:
        return []
    row = _ok(STUD, size)
    if row is None or _nut_parts(size) is None:
        want = float(size[1:]) if size[1:].replace(".", "").isdigit() else 10
        return [("thread_size", f"{STUD}~900 双头螺柱没有 {size}（或无配套 {NUT} 螺母、{WASHER} 垫圈），需取标准规格", _size_options(STUD, want))]
    out = []
    std = _stud_standard(v)
    mat = str(v.get("screw_in_material") or "steel")
    ok_stds = [s for s in STUD_STANDARDS if row[f"bm_{s[5:]}"] is not None and (mat not in SCREW_IN or row[f"bm_{s[5:]}"] >= SCREW_IN[mat][1] * row["d"] - 0.5)]
    std_opts = [(f"{s}（bm = {row[f'bm_{s[5:]}']:g}）", s, i == 0) for i, s in enumerate(ok_stds)]
    if std not in STUD_STANDARDS or row[f"bm_{std[5:]}"] is None:
        out.append(("standard", f"{std} 没有 {size} 螺柱（表 6-1-105 印为 —），需换标准", std_opts))
    elif mat in SCREW_IN and row[f"bm_{std[5:]}"] < SCREW_IN[mat][1] * row["d"] - 0.5:
        out.append(("standard", f"{std} 拧入端 bm = {row[f'bm_{std[5:]}']:g} mm，拧入{SCREW_IN[mat][2]}件需 bm ≥ {SCREW_IN[mat][1]:g}d（表 6-1-105 注 5）", std_opts))
    if v.get("length_mm") and float(v["length_mm"]) not in row["lengths"]:
        want = float(v["length_mm"])
        near = sorted(row["lengths"], key=lambda l: abs(l - want))[:3]
        out.append(("length_mm", f"{size} 双头螺柱没有 l = {want:g} mm（表 6-1-105 长度 {row['lengths'][0]:g}~{row['lengths'][-1]:g}）", [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(near)]))
    elif not out and stud_row(v) is None and v.get("clamp_thickness_mm"):
        out.append(("clamp_thickness_mm", f"{size} 最长的螺柱 l = {row['lengths'][-1]:g} mm 夹不住 {float(v['clamp_thickness_mm']):g} mm 厚的零件", []))
    if out or stud_row(v) is None:
        return out
    x = _stud(v)
    if x["l"] < x["clamp"] + x["stack"] - 1e-9 or x["l"] - x["b"] > x["clamp"] + x["washer"]["h"] + 1e-9:
        ok = [l for l, b in zip(row["lengths"], row["b"]) if l >= x["clamp"] + x["stack"] - 1e-9 and l - b <= x["clamp"] + x["washer"]["h"] + 1e-9][:3]
        out.append(("length_mm", f"{size}x{x['l']:g} 螺柱夹紧 {x['clamp']:g} mm：需 l ≥ 夹紧 + 垫圈 {x['washer']['h']:g} + 螺母 {x['nut']['m']:g} + 2P = {x['clamp'] + x['stack']:g}，"
                                 f"且螺纹 b 伸到垫圈下方（l − b ≤ {x['clamp'] + x['washer']['h']:g}）", [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(ok)]))
    return out


def _stud_length_options(v: Values) -> list[tuple[str, str, bool]]:
    row = _ok(STUD, _size(v))
    return [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate((row or {"lengths": []})["lengths"][:5])]


def stud_frames(v: Values):
    x = _stud(v)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "screw_in": ("plane", [Frame((0, 0, -x["bm"]), DOWN, PX)]),
            "seat": ("plane", [Frame((0, 0, x["clamp"]), DOWN, PX)]), "top": ("plane", [Frame((0, 0, x["l"]), UP, PX)])}


def _hex(s: float, h: float, bore: float):
    from build123d import Align, Cylinder, RegularPolygon, extrude

    return extrude(RegularPolygon(s / math.sqrt(3), 6), h) - Cylinder(bore / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))


def _washer(w: dict):
    from build123d import Align, Cylinder

    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    return Cylinder(w["d2"] / 2, w["h"], align=mn) - Cylinder(w["d1"] / 2, w["h"], align=mn)


def stud_gen(v: Values):
    from build123d import Align, Compound, Cylinder, Pos

    x = _stud(v)
    d = x["row"]["d"]
    stud = Pos(0, 0, -x["bm"]) * Cylinder(d / 2, x["bm"] + x["l"], align=(Align.CENTER, Align.CENTER, Align.MIN))
    washer = Pos(0, 0, x["clamp"]) * _washer(x["washer"])
    nut = Pos(0, 0, x["clamp"] + x["washer"]["h"]) * _hex(x["nut"]["s"], x["nut"]["m"], d)
    return Compound([stud, washer, nut])


def _across(washer: dict, nut: dict) -> tuple[float, float]:
    """Plan extent of washer and nut: the hexagon's corners lie on X."""
    return max(washer["d2"], 2 * nut["s"] / math.sqrt(3)), max(washer["d2"], nut["s"])


def stud_bbox(v: Values):
    x = _stud(v)
    return (*_across(x["washer"], x["nut"]), x["bm"] + x["l"])


def stud_looked_up(v: Values) -> list[tuple]:
    x = stud_row(v)
    if x is None:
        return []
    size, rule = _size(v), f"{x['standard']} {_size(v)}x{x['l']:g} (table 6-1-105)"
    return [("standard", "螺柱标准", x["standard"], None, f"screw-in end by material (table 6-1-105 note 5)"),
            ("length_mm", "公称长度 l", x["l"], "mm", rule if v.get("length_mm") else f"clamp {x['clamp']:g} + washer + nut + 2P -> shortest table length; {rule}"),
            ("screw_in_length_mm", "拧入端 bm", x["bm"], "mm", rule), ("thread_length_mm", "旋螺母端螺纹 b", x["b"], "mm", rule),
            ("clamp_thickness_mm", "夹紧厚度", x["clamp"], "mm", "stated" if v.get("clamp_thickness_mm") else f"l - washer - nut - {TAIL_PITCHES}P (largest clamp)"),
            ("nut", "螺母", f"{NUT} {size}", None, f"{NUT} {size}: m {x['nut']['m']:g}, s {x['nut']['s']:g}"),
            ("washer", "垫圈", f"{WASHER} {size[1:]}", None, f"{WASHER} {size}: d1 {x['washer']['d1']:g}, d2 {x['washer']['d2']:g}, h {x['washer']['h']:g}"),
            ("tapped_depth_mm", "螺纹孔最小深度", x["bm"], "mm", "the screw-in end bm")]


# ---- GB/T 799 anchor bolt ------------------------------------------------------------------------

def anchor_row(v: Values) -> dict | None:
    """Bolt, site rules, nuts and washer, the exposed length above the base and the bolt length: a stated
    length, else the shortest GB/T 799 length that leaves the minimum hooked embedment (table 1-12-8)."""
    size = _size(v)
    row, site = _ok(ANCHOR, size), _ok(SITE, size)
    nuts = str(v.get("nuts") or "one")
    parts = _nut_parts(size, nuts)
    if row is None or site is None or parts is None or v.get("base_thickness_mm") is None:
        return None
    nut, washer, thin = parts
    p = row["pitch"]
    exposed = site["L3"] if nuts == "one" else washer["h"] + nut["m"] + thin["m"] + DOUBLE_NUT_TAIL_PITCHES * p
    below = float(v["base_thickness_mm"]) + float(v.get("grout_mm") or 0)
    embed_min = site["embed_hooked"][0] if site.get("embed_hooked") else None
    if v.get("length_mm"):
        length = float(v["length_mm"])
        if length not in row["lengths"]:
            return None
    else:
        need = exposed + below + (embed_min or 0)
        length = next((l for l in row["lengths"] if l >= need - 1e-9), None)
        if length is None:
            return None
    return {"row": row, "site": site, "nut": nut, "washer": washer, "thin": thin, "nuts": nuts, "exposed": exposed, "below": below,
            "l": length, "embed": length - exposed - below, "embed_min": embed_min}


def _anchor(v: Values) -> dict:
    x = anchor_row(v)
    if x is None:
        raise ValueError(f"{ANCHOR} has no anchor bolt {_size(v)} x {v.get('length_mm') or '?'} for the stated base")
    return x


def anchor_problems(v: Values, base_hole: float | None = None) -> list[str]:
    """Self-checks: the exposed length above the base (table 1-12-5: L3 = 2d with one nut and washer, the
    end 1.5P..5P beyond double nuts) holds the washer and nuts, the thread b reaches into the base hole,
    the embedment meets table 1-12-8 (hooked), and the base hole clears the bolt."""
    x = _anchor(v)
    r, d, p, out = x["row"], x["row"]["d"], x["row"]["pitch"], []
    on_top = x["washer"]["h"] + x["nut"]["m"] + (x["thin"]["m"] if x["thin"] else 0)
    tail = x["exposed"] - on_top
    lo = 1.5 * p if x["nuts"] == "two" else 0.0
    if tail < lo - 1e-9 or (x["nuts"] == "two" and tail > 5 * p + 1e-9):
        out.append(f"bolt end {tail:g} beyond the nuts is outside {x['site']['L2_min_P']:g}P..{x['site']['L2_max_P']:g}P" if x["nuts"] == "two"
                   else f"exposed L3 {x['exposed']:g} does not hold washer + nut {on_top:g}")
    if r["b_min"] < x["exposed"] + 1e-9:
        out.append(f"thread b {r['b_min']:g} does not reach below the washer seat (exposed {x['exposed']:g})")
    if x["embed_min"] is not None and x["embed"] < x["embed_min"] - 1e-9:
        out.append(f"embedment {x['embed']:g} < {x['embed_min']:g} (table 1-12-8, hooked)")
    if base_hole is not None and base_hole <= d:
        out.append(f"base hole Ø{base_hole:g} does not clear d {d:g}")
    return out


def _anchor_conflicts(v: Values) -> list[tuple[str, str, list]]:
    size = _size(v)
    if not size:
        return []
    row, site = _ok(ANCHOR, size), _ok(SITE, size)
    if row is None or site is None or _nut_parts(size, str(v.get("nuts") or "one")) is None:
        want = float(size[1:]) if size[1:].replace(".", "").isdigit() else 20
        rows = sorted((r for r in library.rows(ANCHOR) if _ok(SITE, r["designation"]) and _nut_parts(r["designation"], str(v.get("nuts") or "one"))), key=lambda r: abs(r["d"] - want))[:3]
        return [("thread_size", f"{ANCHOR} 地脚螺栓没有 {size}（或无安装尺寸、配套螺母垫圈），需取标准规格", [(r["designation"], r["designation"], i == 0) for i, r in enumerate(rows)])]
    if v.get("base_thickness_mm") is None:
        return []
    if v.get("length_mm") and float(v["length_mm"]) not in row["lengths"]:
        want = float(v["length_mm"])
        return [("length_mm", f"{ANCHOR} {size} 没有 l = {want:g} mm（{row['lengths'][0]:g}~{row['lengths'][-1]:g}）",
                 [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(sorted(row["lengths"], key=lambda l: abs(l - want))[:3])])]
    x = anchor_row(v)
    if x is None:
        return [("length_mm", f"{ANCHOR} {size} 最长 {row['lengths'][-1]:g} mm，不够埋入深度加底座和外露长度", [])]
    if x["embed_min"] is not None and x["embed"] < x["embed_min"] - 1e-9:
        ok = [l for l in row["lengths"] if l - x["exposed"] - x["below"] >= x["embed_min"] - 1e-9][:3]
        return [("length_mm", f"{size}x{x['l']:g} 埋入 {x['embed']:g} mm，小于表 1-12-8 弯钩式最小埋入深度 {x['embed_min']:g} mm",
                 [(f"{l:g} mm", f"{l:g}", i == 0) for i, l in enumerate(ok)])]
    return []


def anchor_frames(v: Values):
    x = _anchor(v)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "seat": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "foundation": ("plane", [Frame((0, 0, -x["below"]), UP, PX)]), "top": ("plane", [Frame((0, 0, x["exposed"]), UP, PX)])}


def _hook(x: dict) -> tuple[float, float, float]:
    """Bend radius to the centreline, z of the bend centre and z of the bolt's lowest point."""
    r, d = x["row"]["D"] / 2 + x["row"]["d"] / 2, x["row"]["d"]
    bottom = x["exposed"] - x["l"]
    return r, bottom + r + d / 2, bottom


def anchor_gen(v: Values):
    from build123d import Align, Compound, Cylinder, Keep, Location, Plane, Pos, Torus

    x = _anchor(v)
    d = x["row"]["d"]
    r, zc, bottom = _hook(x)
    mx = (Align.CENTER, Align.CENTER, Align.MAX)
    shank = Pos(0, 0, x["exposed"]) * Cylinder(d / 2, x["exposed"] - zc, align=mx)
    bend = (Location((r, 0, zc), (90, 0, 0)) * Torus(r, d / 2)).split(Plane.XY.offset(zc), keep=Keep.BOTTOM)
    leg = Pos(2 * r, 0, zc) * Cylinder(d / 2, max(bottom + x["row"]["h"] - zc, d), align=(Align.CENTER, Align.CENTER, Align.MIN))
    parts = [shank + bend + leg, _washer(x["washer"])]
    z = x["washer"]["h"]
    for nut in (x["nut"], x["thin"]):
        if nut:
            parts.append(Pos(0, 0, z) * _hex(nut["s"], nut["m"], d))
            z += nut["m"]
    return Compound(parts)


def anchor_bbox(v: Values):
    x = _anchor(v)
    r, _, _ = _hook(x)
    d = x["row"]["d"]
    across_x, across_y = _across(x["washer"], x["nut"])
    return across_x / 2 + max(across_x / 2, 2 * r + d / 2), across_y, x["l"]


def anchor_looked_up(v: Values) -> list[tuple]:
    x = anchor_row(v)
    if x is None:
        return []
    size, r, s = _size(v), x["row"], x["site"]
    rule = f"{ANCHOR} {size}x{x['l']:g} (table 6-1-99)"
    exposed_rule = ("one nut and washer: L3 = 2d (table 1-12-5)" if x["nuts"] == "one"
                    else f"washer + nut + thin nut + {DOUBLE_NUT_TAIL_PITCHES}P (table 1-12-5: end 1.5P..5P beyond double nuts)")
    out = [("length_mm", "公称长度 l", x["l"], "mm", rule if v.get("length_mm") else f"exposed + base + grout + min embedment -> shortest length; {rule}"),
           ("exposed_length_mm", "底座上外露长度", x["exposed"], "mm", exposed_rule),
           ("embedment_mm", "埋入深度", x["embed"], "mm", f"l - exposed - base - grout; minimum {x['embed_min']:g} (table 1-12-8, hooked)" if x["embed_min"] else "l - exposed - base - grout; table 1-12-8 has no value for this size"),
           ("thread_length_mm", "螺纹长度 b", r["b_min"], "mm", rule), ("hook_height_mm", "钩高 h", r["h"], "mm", rule),
           ("bend_diameter_mm", "弯钩内径 D", r["D"], "mm", rule), ("blank_length_mm", "展开长度 l1", x["l"] + r["l1_extra"], "mm", f"l + {r['l1_extra']:g} (table 6-1-99)"),
           ("base_hole_mm", "底座孔径 D（大于 d）", s["base_hole_D"], "mm", f"table 1-12-4: d {size} < D {s['base_hole_D']:g}"),
           ("nut", "螺母", f"{NUT} {size}", None, f"m {x['nut']['m']:g}, s {x['nut']['s']:g}"),
           ("washer", "垫圈", f"{WASHER} {size[1:]}", None, f"h {x['washer']['h']:g}, d2 {x['washer']['d2']:g}")]
    if x["thin"]:
        out.append(("lock_nut", "锁紧薄螺母", f"{THIN_NUT} {size}", None, f"m {x['thin']['m']:g}"))
    return out


def specs(P, M) -> dict[str, Any]:
    return {
        "stud_joint": M("Double end stud with nut and washer (GB/T 897-900, GB/T 6170, GB/T 97.1)", [
            P("thread_size", "螺纹规格", None, "str", required=True, options=lambda v: _size_options(STUD, 10)),
            P("screw_in_material", "拧入件材料", None, "str", default="steel", choices=MATERIALS),
            P("standard", "螺柱标准（GB/T 897~900）", None, "str"), P("clamp_thickness_mm", "被连接件厚度"),
            P("length_mm", "公称长度 l", required=lambda v: not v.get("clamp_thickness_mm"), options=_stud_length_options)],
            stud_frames, stud_gen, stud_bbox,
            "axis (z = 0 on the tapped part's face, +Z out: mate coaxial to the tapped part's holes; copies go to every hole), "
            "screw_in (end of bm), seat (washer underside on the clamped part, z = clamp thickness), top; the stud standard follows "
            "screw_in_material (bm = d steel, 1.25d cast iron, 2d aluminium), lengths, b, nut and washer come from the tables",
            conflicts=_stud_conflicts, looked_up=stud_looked_up),
        "anchor_bolt": M("Hooked anchor bolt with nut and washer (GB/T 799, GB/T 6170, GB/T 97.1)", [
            P("thread_size", "螺纹规格", None, "str", required=True, options=lambda v: _size_options(ANCHOR, 20)),
            P("base_thickness_mm", "设备底座厚度", required=True), P("grout_mm", "二次灌浆层厚度", default=0),
            P("nuts", "螺母数", None, "str", default="one", choices=("one", "two")), P("length_mm", "公称长度 l")],
            anchor_frames, anchor_gen, anchor_bbox,
            "axis (z = 0 on top of the machine base, +Z up: mate coaxial to the base's bolt holes; copies go to every hole), seat (washer "
            "underside), foundation (top of the concrete, base + grout below), top (bolt end); exposed length (table 1-12-5), embedment "
            "(table 1-12-8), base hole (table 1-12-4) and the GB/T 799 length come from the tables",
            conflicts=_anchor_conflicts, looked_up=anchor_looked_up),
    }
