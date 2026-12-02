"""Ball screws (GB/T 17587.2 diameter/lead combinations) with JB/T 3162 fixed and support shaft ends,
and JB/T 9893 internal-circulation flanged ball nuts.

Screw layout along +Z from the drive end: drive journal d1, lock-nut thread M (L2), fixed bearing
journal d (L1, table 13-1-26 DF combination), the grooved length the user gives, then the support
journal of table 13-1-30. The fixed end takes a GB/T 292 angular contact bearing_pair face to face
(DF); the support end takes the GB/T 276 deep groove bearing table 13-1-30 recommends.

Simplified, labelled: the ball groove is a single-start semicircular helix of radius 0.3 Ph (the
standard does not tabulate ball diameter); the lock-nut thread is a plain cylinder of its major
diameter; keyways, drive heads and the support journal's retaining-ring groove are not modelled. The
nut is a flanged sleeve with a 0.5 mm radial bore clearance over d0 and no balls or return tubes;
its length is a user dimension because the handbook states nut length is not standardized (p762).
The handbook recommends JB/T 8564 60 degree thrust angular contact bearings for machine-tool fixed
ends; the GB/T 292 pair stands in for them.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
COMBOS, NUTS, FIXED, SUPPORT = "GB/T 17587.2", "JB/T 9893", "JB/T 3162 fixed end", "JB/T 3162 support end"
NUT_CLEARANCE = 0.5  # radial, engineering assumption
# Cap screw for the printed counterbored hole D5/D6/h, which note 2 of table 13-1-15 takes from GB/T 152.2.
BOLTS = {5.5: "M5", 6.6: "M6", 9: "M8", 11: "M10", 13.5: "M12", 17.5: "M16", 22: "M20"}


def _ok(rows):
    return [r for r in rows if r.get("status") != "unverified"]


def parse(v: Values) -> tuple[float, float] | None:
    """'1605', '16x5' or '16×5' -> (16, 5)."""
    s = str(v.get("designation") or "").upper().replace(" ", "").replace("×", "X")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.fullmatch(r"(\d{2,3})(\d{2})", s)
    return (float(m.group(1)), float(m.group(2))) if m else None


def combo(v: Values) -> dict | None:
    p = parse(v)
    return library.get(COMBOS, f"{p[0]:g}x{p[1]:g}") if p else None


def fixed_row(v: Values) -> dict | None:
    p = parse(v)
    r = library.get(FIXED, f"{p[0]:g}-DF") if p else None
    return r if r and r.get("status") != "unverified" else None


def support_row(v: Values) -> dict | None:
    p = parse(v)
    return next((r for r in _ok(library.rows(SUPPORT)) if p and r["d0"] == p[0]), None) if p else None


def nut_row(v: Values) -> dict | None:
    p = parse(v)
    return next((r for r in _ok(library.rows(NUTS)) if p == (r["d0"], r["Ph0"])), None) if p else None


def groove_radius(lead: float) -> float:
    return 0.3 * lead


def _designation_options(v: Values, need) -> list[tuple[str, str, bool]]:
    rows = [r for r in library.rows(COMBOS) if need({"designation": r["designation"]})]
    p = parse(v) or (16, 5)
    rows.sort(key=lambda r: (abs(r["d0"] - p[0]), not r["preferred"], abs(r["Ph0"] - p[1])))
    return [(f"{r['designation']}{' (preferred)' if r['preferred'] else ''}", r["designation"], i == 0) for i, r in enumerate(rows[:6])]


def _screw_ok(v):
    return combo(v) is not None and fixed_row(v) is not None and support_row(v) is not None


def _nut_ok(v):
    return combo(v) is not None and nut_row(v) is not None


def layout(v: Values) -> dict:
    d0, lead = parse(v)
    f, s = fixed_row(v), support_row(v)
    drive = f["L"] - f["L1"] - f["L2"]
    z_thread = drive + f["L2"]
    z_groove = z_thread + f["L1"]
    z_support = z_groove + float(v["thread_length_mm"])
    return {"d0": d0, "lead": lead, "fixed": f, "support": s, "drive": drive, "z_thread": z_thread,
            "z_groove": z_groove, "z_support": z_support, "length": z_support + s["L1"] + s["n_min"],
            "M": float(re.match(r"M(\d+(?:\.\d+)?)", f["M"]).group(1))}


def screw_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("designation"):
        return []
    p = parse(v)
    if combo(v) is None:
        return [("designation", f"{v['designation']} 不在 GB/T 17587.2 标准组合（表 13-1-14）中，不替换为相近规格", _designation_options(v, _screw_ok))]
    if fixed_row(v) is None or support_row(v) is None:
        return [("designation", f"d0={p[0]:g} 不在 JB/T 3162 固定端（表 13-1-26，d0 16~63）与支承端（表 13-1-30）轴端表中", _designation_options(v, _screw_ok))]
    out = []
    if v.get("thread_length_mm") is not None and float(v["thread_length_mm"]) <= 2 * p[1]:
        out.append(("thread_length_mm", "螺纹（滚道）长度须大于两个导程", []))
    if v.get("fixed_combination", "DF") != "DF":
        out.append(("fixed_combination", "目前只建模 DF（成对面对面）固定端；TFT/QFC 轴颈长度仅有数据", [("DF", "DF", True)]))
    if v.get("stroke_mm") is not None and float(v["stroke_mm"]) < 0:
        out.append(("stroke_mm", "行程不得为负", []))
    for name, _, value, _, _ in screw_looked_up(v) if v.get("thread_length_mm") else []:
        if v.get(name) is not None and str(v[name]) != str(value) and v[name] != value:
            out.append((name, f"标准尺寸为 {value}，不替换用户输入", [(str(value), str(value), True)]))
    return out


def screw_looked_up(v: Values) -> list[tuple]:
    if not _screw_ok(v):
        return []
    c, f, s = combo(v), fixed_row(v), support_row(v)
    rf, rs, rc = f"JB/T 3162-2011, handbook table 13-1-26, {f['designation']}", f"JB/T 3162-2011, handbook table 13-1-30", f"GB/T 17587.2-1998, table 13-1-14"
    return [("nominal_diameter_mm", "公称直径 d0", c["d0"], "mm", rc), ("lead_mm", "公称导程 Ph0", c["Ph0"], "mm", rc + (" (preferred)" if c["preferred"] else "")),
            ("fixed_journal_mm", "固定端轴颈 d", f["d"], "mm", rf), ("fixed_journal_length_mm", "固定端轴颈长 L1", f["L1"], "mm", rf),
            ("lock_nut_thread", "锁紧螺纹 M", f["M"], None, rf), ("drive_journal_mm", "驱动轴颈 d1", f["d1"], "mm", rf),
            ("support_journal_mm", "支承端轴颈 d", s["journal_d"], "mm", rs), ("support_journal_length_mm", "支承端轴颈长 L1", s["L1"], "mm", rs),
            ("support_bearing", "支承端推荐轴承", s["designation"], None, rs + " (6xxx-2Z; GB/T 276 boundary dimensions)"),
            ("overall_length_mm", "丝杠全长", layout(v)["length"], "mm", "drive end + L2 + L1 + thread length + support L1 + minimum end margin n")]


def screw_frames(v: Values):
    lay = layout(v)
    B = library.get("GB/T 276", lay["support"]["designation"])["B"]
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "groove_start": ("axis", [Frame((0, 0, lay["z_groove"]), UP, PX)]),
            # fixed bearing pair: its shoulder sits on the groove section's end face and runs towards the drive end
            "fixed_end": ("axis", [Frame((0, 0, lay["z_groove"]), DOWN, PX)]),
            # support bearing (axis at mid-width) against the groove section's other end face
            "support_end": ("axis", [Frame((0, 0, lay["z_support"] + B / 2), UP, PX)]),
            "drive_end": ("axis", [Frame((0, 0, lay["drive"] / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, lay["length"]), UP, PX)])}


def screw_generate(v: Values):
    from build123d import Align, Circle, Cylinder, Helix, Plane, Pos, sweep

    lay = layout(v)
    f, s = lay["fixed"], lay["support"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    T = float(v["thread_length_mm"])
    eps = 0.001  # Workaround: internal 1 µm overlaps avoid coincident-face union failures.
    helix = Helix(pitch=lay["lead"], height=T, radius=lay["d0"] / 2)
    # Simplification: circular groove in the radial/axial plane, swept with the helix.
    groove = sweep(Plane.XZ * Pos(lay["d0"] / 2, 0) * Circle(groove_radius(lay["lead"])), path=helix, is_frenet=True)
    body = Pos(0, 0, lay["z_groove"]) * Cylinder(lay["d0"] / 2, T, align=mn)
    for z, dia, h in ((0, f["d1"], lay["drive"]), (lay["drive"], lay["M"], f["L2"]), (lay["z_thread"], f["d"], f["L1"]), (lay["z_support"], s["journal_d"], s["L1"] + s["n_min"])):
        start = max(0, z - eps)
        end = min(lay["length"], z + h + eps)
        body = body + Pos(0, 0, start) * Cylinder(dia / 2, end - start, align=mn)
    return body - Pos(0, 0, lay["z_groove"]) * groove


def screw_bbox(v: Values):
    lay = layout(v)
    return lay["d0"], lay["d0"], lay["length"]


def screw_checks(v: Values) -> list[tuple[str, bool, str]]:
    lay, c = layout(v), combo(v)
    return [("combination_from_standard", True,
             f"{c['designation']} is a GB/T 17587.2 combination{' (preferred)' if c['preferred'] else ''}; fixed end {lay['fixed']['designation']} d {lay['fixed']['d']:g} x L1 {lay['fixed']['L1']:g}, "
             f"{lay['fixed']['M']}, drive d1 {lay['fixed']['d1']:g}; support d {lay['support']['journal_d']:g} x {lay['support']['L1']:g} for {lay['support']['designation']} (JB/T 3162)")]


def nut_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("designation"):
        return []
    if _nut_ok(v):
        out = []
        if v.get("length_mm") is not None and float(v["length_mm"]) <= nut_row(v)["B"]:
            out.append(("length_mm", "螺母长度须大于标准法兰厚度", []))
        for name, _, value, _, _ in nut_looked_up(v):
            if v.get(name) is not None and str(v[name]) != str(value) and v[name] != value:
                out.append((name, f"标准尺寸为 {value}，不替换用户输入", [(str(value), str(value), True)]))
        return out
    why = "不在 GB/T 17587.2 标准组合中" if combo(v) is None else "没有 JB/T 9893 内循环螺母安装尺寸（表 13-1-15）"
    return [("designation", f"{v['designation']} {why}，不替换为相近规格", _designation_options(v, _nut_ok))]


def nut_looked_up(v: Values) -> list[tuple]:
    if not _nut_ok(v):
        return []
    r = nut_row(v)
    rule = f"JB/T 9893-1999, handbook table 13-1-15, {r['designation']}"
    return [(k, label, r[col], "mm", rule) for k, label, col in (
        ("body_diameter_mm", "螺母定位直径 D1", "D1"), ("flange_diameter_mm", "法兰外径 D", "D"), ("bolt_circle_mm", "螺栓分布圆 D4", "D4"),
        ("flange_thickness_mm", "法兰厚 B", "B"), ("bolt_hole_mm", "螺栓孔 D5", "D5"), ("counterbore_mm", "沉孔 D6", "D6"), ("counterbore_depth_mm", "沉孔深 h", "h"))] + [
        ("bolt_size", "法兰螺钉", BOLTS[r["D5"]], None, f"counterbored hole D5 {r['D5']:g} / D6 {r['D6']:g} follows GB/T 152.2 for this cap screw (note 2)")]


def _nut_holes(v: Values) -> dict:
    from .engine import HoleSet

    r, H = nut_row(v), float(v["length_mm"])
    pts = [((r["D4"] / 2 * math.cos(math.radians(30 + 60 * k)), r["D4"] / 2 * math.sin(math.radians(30 + 60 * k)), H), (0.0, 0.0, -1.0)) for k in range(6)]
    return {"bolt_holes": HoleSet(pts, r["B"], BOLTS[r["D5"]], "clearance", r["D5"])}


def nut_frames(v: Values):
    from .engine import hole_frames_of

    H = float(v["length_mm"])
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "centre": ("axis", [Frame((0, 0, H / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "mount": ("plane", [Frame((0, 0, H), UP, PX)]),
            "top": ("plane", [Frame((0, 0, H), UP, PX)]), **hole_frames_of(_nut_holes(v))}


def nut_generate(v: Values):
    from build123d import Align, Cylinder, Pos

    r, H = nut_row(v), float(v["length_mm"])
    d0 = parse(v)[0]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(r["D1"] / 2, H, align=mn) + Pos(0, 0, H - r["B"]) * Cylinder(r["D"] / 2, r["B"], align=mn)
    body -= Cylinder(d0 / 2 + NUT_CLEARANCE, H, align=mn)
    for (x, y, z), _ in _nut_holes(v)["bolt_holes"].pts:
        body -= Pos(x, y, H - r["B"]) * Cylinder(r["D5"] / 2, r["B"], align=mn)
        body -= Pos(x, y, H - r["h"]) * Cylinder(r["D6"] / 2, r["h"], align=mn)
    return body


def nut_bbox(v: Values):
    D = nut_row(v)["D"]
    return D, D, float(v["length_mm"])


def nut_checks(v: Values) -> list[tuple[str, bool, str]]:
    r, H = nut_row(v), float(v["length_mm"])
    return [("mounting_from_standard", True, f"{r['designation']}: D1 {r['D1']:g}, D {r['D']:g}, D4 {r['D4']:g}, B {r['B']:g}, 6 x Ø{r['D5']:g}/Ø{r['D6']:g}x{r['h']:g} (JB/T 9893 table 13-1-15)"),
            ("nut_length", H > r["B"], f"nut length {H:g} > flange B {r['B']:g}; length is not standardized (user dimension)")]


def specs(P, M) -> dict[str, Any]:
    return {
        "ball_screw": M("Ball screw with JB/T 3162 fixed (DF) and support shaft ends", [
            P("designation", "规格（d0×Ph0 或代号如 1605）", None, "str", required=True, options=lambda v: _designation_options(v, _screw_ok)),
            P("thread_length_mm", "螺纹（滚道）长度", required=True),
            P("fixed_combination", "固定端轴承组合", None, "str", default="DF", choices=("DF", "TFT", "QFC")),
            P("nominal_diameter_mm", "要求的公称直径"), P("lead_mm", "要求的导程"),
            P("stroke_mm", "行程")],
            screw_frames, screw_generate, screw_bbox,
            "axis (z = 0 at the drive end, +Z along the screw); fixed_end (shoulder at the groove start, pointing to the drive end: mate a GB/T 292 "
            "bearing_pair axis coaxial, face_to_face = DF); support_end (mate the axis of the GB/T 276 bearing table 13-1-30 recommends); "
            "drive_end (mid drive journal d1: mate a coupling); groove_start. Shaft ends from JB/T 3162; grooved length is the user's. "
            "Simplified semicircular groove r = 0.3 Ph, plain lock-nut thread, no keyway or retaining-ring groove.",
            conflicts=screw_conflicts, looked_up=screw_looked_up),
        "ball_nut": M("JB/T 9893 internal-circulation flanged ball nut", [
            P("designation", "规格（d0×Ph0 或代号如 1605）", None, "str", required=True, options=lambda v: _designation_options(v, _nut_ok)),
            P("length_mm", "螺母长度", required=True), P("flange_diameter_mm", "要求的法兰直径")],
            nut_frames, nut_generate, nut_bbox,
            "axis (z = 0 at the plain end: mate coaxial to a ball_screw's axis with offset), mount / top (flange face at z = length: coincident "
            "to a carriage bracket), bolt_holes (6 on D4). Flange dimensions from JB/T 9893; length is the user's (not standardized). "
            "Plain bore d0 + 1 mm, no balls or return channels.",
            holes=_nut_holes, hole_names=("bolt_holes",), conflicts=nut_conflicts, looked_up=nut_looked_up),
    }
