"""GB/T 5796 trapezoidal lead screws and nuts.

Thread dimensions come only from table 6-1-8 (GB/T 5796.3) and the profile from table 6-1-7
(GB/T 5796.1); the nut's length of engagement is grouped by table 6-1-11. The nut body (length and
outside diameter) and the screw's plain journals are user dimensions: no handbook table gives them.

Simplified, labelled: single-start right-hand threads at the maximum material profile (30 degree
flanks, flat crest and root, no root radii R1/R2, no tolerance zones); the nut is a plain bronze
sleeve without a flange; the screw's journals are plain cylinders without shoulders, keyways or
lock-nut threads. Screw and nut flanks touch at the pitch diameter, so the pair is excluded from
the interference check and checked by designation instead.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
DIMS = "GB/T 5796.3"
PROFILE = "GB/T 5796.1"
ENGAGEMENT = "Trapezoidal thread engagement"
TAN15 = math.tan(math.radians(15))


def designation(text: Any) -> str:
    m = re.fullmatch(r"\s*TR\s*(\d+(?:\.\d+)?)\s*[X×*]\s*(\d+(?:\.\d+)?)\s*", str(text or "").upper())
    return f"Tr{float(m.group(1)):g}x{float(m.group(2)):g}" if m else str(text or "")


def thread_row(v: Values) -> dict | None:
    r = library.get(DIMS, designation(v.get("thread")))
    return r if r and r.get("status") != "unverified" else None


def _row(v: Values) -> dict:
    r = thread_row(v)
    if r is None:
        raise ValueError(f"{DIMS} has no verified row for {v.get('thread')}")
    return r


def profile(pitch: float) -> dict:
    return library.get(PROFILE, f"{pitch:g}")


def engagement(d: float, pitch: float) -> dict | None:
    return next((r for r in library.rows(ENGAGEMENT) if r["d_over"] < d <= r["d_upto"] and r["P"] == pitch and r.get("status") != "unverified"), None)


def _thread_options(v: Values) -> list[tuple[str, str, bool]]:
    m = re.search(r"(\d+(?:\.\d+)?)", str(v.get("thread") or ""))
    want = float(m.group(1)) if m else 24.0
    rows = [r for r in library.rows(DIMS) if r.get("status") != "unverified"]
    rows.sort(key=lambda r: (abs(r["d"] - want), r["series"], r["P"]))
    return [(f"{r['designation']}（第{r['series']}系列）", r["designation"], i == 0) for i, r in enumerate(rows[:6])]


def _thread_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("thread") or thread_row(v):
        return []
    printed = library.get(DIMS, designation(v["thread"]))
    if printed:
        return [("thread", f"{printed['designation']} 在手册表 6-1-8 中的印刷值与牙型公式不符（标为 unverified），不使用；请选其他螺距或直径", _thread_options(v))]
    return [("thread", f"GB/T 5796.3（表 6-1-8）没有 {v['thread']}，需取标准直径与螺距组合，不替换为相近规格", _thread_options(v))]


def _thread_length(v: Values) -> float:
    return float(v["length_mm"]) - 2 * float(v.get("journal_length_mm") or 0)


# ---- screw ---------------------------------------------------------------------------------------

def screw_conflicts(v: Values) -> list[tuple[str, str, list]]:
    out = _thread_conflicts(v)
    r = thread_row(v)
    if r:
        for key, col in (("nominal_diameter_mm", "d"), ("pitch_mm", "P")):
            if v.get(key) is not None and float(v[key]) != r[col]:
                out.append((key, f"与 {r['designation']} 的 {col}={r[col]:g} mm 冲突；保留用户值，不替换", [(f"{r[col]:g}", f"{r[col]:g}", False)]))
    jd, jl = v.get("journal_diameter_mm"), v.get("journal_length_mm")
    if (jd is None) != (jl is None):
        out.append(("journal_diameter_mm" if jd is None else "journal_length_mm", "支承轴颈需同时给出直径和长度（两端相同）", []))
    elif jd is not None and r:
        if not 0 < float(jd) < r["d3"]:
            out.append(("journal_diameter_mm", f"轴颈直径须小于螺纹小径 d3={r['d3']:g} mm，才能在螺纹两端车出", []))
        if v.get("length_mm") and not 0 < 2 * float(jl) < float(v["length_mm"]):
            out.append(("journal_length_mm", "两端轴颈总长须短于丝杠全长", []))
    if v.get("length_mm") is not None and float(v["length_mm"]) <= 0:
        out.append(("length_mm", "丝杠长度须为正", []))
    return out


def screw_looked_up(v: Values) -> list[tuple]:
    r = thread_row(v)
    if r is None:
        return []
    p = profile(r["P"])
    rule = f"GB/T 5796.3-2005, handbook table 6-1-8, {r['designation']}"
    return [("table_major_diameter_mm", "大径 d", r["d"], "mm", rule), ("table_pitch_mm", "螺距 P", r["P"], "mm", rule),
            ("pitch_diameter_mm", "中径 d2", r["d2"], "mm", rule), ("minor_diameter_mm", "外螺纹小径 d3", r["d3"], "mm", rule),
            ("crest_clearance_mm", "牙顶间隙 ac", p["ac"], "mm", "GB/T 5796.1-2005, handbook table 6-1-7"),
            ("diameter_series", "直径系列", r["series"], None, rule + "; prefer series 1")]


def screw_frames(v: Values):
    L = float(v["length_mm"])
    jl = float(v.get("journal_length_mm") or 0)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "thread_start": ("axis", [Frame((0, 0, jl), UP, PX)]),
            "end_a": ("axis", [Frame((0, 0, jl / 2), UP, PX)]),
            "end_b": ("axis", [Frame((0, 0, L - jl / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, L), UP, PX)])}


def external_thread(d: float, pitch: float, d3: float, length: float):
    from bd_warehouse.thread import Thread
    from build123d import Align, Cylinder

    d2 = d - 0.5 * pitch
    crest = 0.5 * pitch - (d - d2) * TAN15
    root = 0.5 * pitch + (d2 - d3) * TAN15
    teeth = Thread(apex_radius=d / 2, apex_width=crest, root_radius=d3 / 2, root_width=root, pitch=pitch, length=length,
                   end_finishes=("fade", "fade"))
    # The core overlaps the thread root by 1 µm so the union is one solid.
    return Cylinder(d3 / 2 + 0.001, length, align=(Align.CENTER, Align.CENTER, Align.MIN)) + teeth


def screw_generate(v: Values):
    from build123d import Align, Cylinder, Pos

    r = _row(v)
    L, jl = float(v["length_mm"]), float(v.get("journal_length_mm") or 0)
    body = Pos(0, 0, jl) * external_thread(r["d"], r["P"], r["d3"], L - 2 * jl)
    if jl:
        jd = float(v["journal_diameter_mm"])
        mn = (Align.CENTER, Align.CENTER, Align.MIN)
        body = body + Cylinder(jd / 2, jl + 0.001, align=mn) + Pos(0, 0, L - jl - 0.001) * Cylinder(jd / 2, jl + 0.001, align=mn)
    return body


def screw_bbox(v: Values):
    d = _row(v)["d"]
    return d, d, float(v["length_mm"])


def screw_checks(v: Values) -> list[tuple[str, bool, str]]:
    r = _row(v)
    return [("thread_from_standard", True, f"{r['designation']}: d {r['d']:g}, d2 {r['d2']:g}, d3 {r['d3']:g} mm (GB/T 5796.3 table 6-1-8), "
             f"ac {profile(r['P'])['ac']:g} (table 6-1-7); single-start right hand, threaded length {_thread_length(v):g} mm")]


# ---- nut -----------------------------------------------------------------------------------------

def _length_options(v: Values) -> list[tuple[str, str, bool]]:
    r = thread_row(v)
    if r is None:
        return []
    out = []
    for psi, rec in ((2.0, True), (1.2, False), (2.5, False)):
        h = math.ceil(psi * r["d2"])
        out.append((f"{h} mm（ψ={psi:g}，H=ψd2，手册表 13-1-4 整体螺母 ψ=1.2~2.5）", f"{h}", rec))
    return out


def nut_conflicts(v: Values) -> list[tuple[str, str, list]]:
    out = _thread_conflicts(v)
    r = thread_row(v)
    if r and v.get("outer_diameter_mm") is not None and float(v["outer_diameter_mm"]) <= r["D4"]:
        out.append(("outer_diameter_mm", f"螺母外径须大于内螺纹大径 D4={r['D4']:g} mm", []))
    if v.get("length_mm") is not None and float(v["length_mm"]) <= 0:
        out.append(("length_mm", "螺母长度须为正", []))
    return out


def nut_looked_up(v: Values) -> list[tuple]:
    r = thread_row(v)
    if r is None:
        return []
    rule = f"GB/T 5796.3-2005, handbook table 6-1-8, {r['designation']}"
    out = [("internal_major_diameter_mm", "内螺纹大径 D4", r["D4"], "mm", rule), ("internal_minor_diameter_mm", "内螺纹小径 D1", r["D1"], "mm", rule),
           ("pitch_diameter_mm", "中径 D2", r["d2"], "mm", rule)]
    e = engagement(r["d"], r["P"])
    if e:
        out += [("engagement_N_min_mm", "N 组旋合长度下限（不含）", e["N_over"], "mm", f"handbook table 6-1-11 ({e['designation']})"),
                ("engagement_N_max_mm", "N 组旋合长度上限", e["N_upto"], "mm", f"handbook table 6-1-11 ({e['designation']})")]
    return out


def nut_frames(v: Values):
    H = float(v["length_mm"])
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "centre": ("axis", [Frame((0, 0, H / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, H), UP, PX)])}


def nut_generate(v: Values, *, flank_allowance_mm: float = 0):
    from bd_warehouse.thread import Thread
    from build123d import Align, Cylinder, Rot

    r = _row(v)
    H, D, P = float(v["length_mm"]), float(v["outer_diameter_mm"]), r["P"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    # Workaround: the sleeve bore overlaps the thread root by 0.05 mm (inside the root clearance
    # region of the tooth) so OCC fuses sleeve and helix into one solid; 1 µm, or trimming longer
    # parts to H, left an empty or split union for about 70 table sizes.
    sleeve = Cylinder(D / 2, H, align=mn) - Cylinder(r["D4"] / 2 - 0.05, H, align=mn)
    d2 = r["d2"]
    teeth = Thread(apex_radius=r["D1"] / 2, apex_width=0.5 * P - (d2 - r["D1"]) * TAN15 - 2 * flank_allowance_mm, root_radius=r["D4"] / 2,
                   root_width=0.5 * P + (r["D4"] - d2) * TAN15 - 2 * flank_allowance_mm, pitch=P, length=H, end_finishes=("square", "square"))
    # Half a turn puts the nut's teeth in the screw's grooves when the nut sits a whole number of pitches
    # from the start of the screw thread (see thread_phase in checks).
    return sleeve + Rot(0, 0, 180) * teeth


def nut_bbox(v: Values):
    D = float(v["outer_diameter_mm"])
    return D, D, float(v["length_mm"])


def nut_checks(v: Values) -> list[tuple[str, bool | None, str]]:
    """(name, passed, message); passed None is a handbook recommendation that is only warned."""
    r = _row(v)
    H = float(v["length_mm"])
    turns, psi = H / r["P"], H / r["d2"]
    out = [("thread_from_standard", True, f"{r['designation']} nut: D4 {r['D4']:g}, D2 {r['d2']:g}, D1 {r['D1']:g} mm (GB/T 5796.3 table 6-1-8)")]
    e = engagement(r["d"], r["P"])
    if e:
        group = "N" if e["N_over"] < H <= e["N_upto"] else "L" if H > e["L_over"] else "S"
        out.append(("engagement_group", group in ("N", "L"),
                    f"length {H:g} mm is group {group} (table 6-1-11: N {e['N_over']:g} < l <= {e['N_upto']:g}, L > {e['L_over']:g}); "
                    + ("group L needs the L tolerance marking" if group == "L" else "short engagement (S) is outside the table's groups" if group == "S" else "normal engagement")))
    out.append(("thread_turns", turns <= 12, f"n = H/P = {turns:.3g} <= 10..12 (handbook table 13-1-4)"))
    out.append(("nut_height_factor", 1.2 <= psi <= 2.5 or None,
                f"ψ = H/d2 = {psi:.3g}; handbook table 13-1-4 recommends 1.2..2.5 for a solid nut (design guidance, not a standard limit)"))
    return out


def specs(P, M) -> dict[str, Any]:
    thread = lambda: P("thread", "梯形螺纹", None, "str", required=True, options=_thread_options)  # noqa: E731 - shared param factory
    return {
        "trapezoidal_screw": M("GB/T 5796 trapezoidal lead screw", [
            thread(), P("length_mm", "丝杠全长", required=True),
            P("journal_diameter_mm", "两端支承轴颈直径"), P("journal_length_mm", "两端支承轴颈长度"),
            P("nominal_diameter_mm", "要求的公称直径"), P("pitch_mm", "要求的螺距"), P("stroke_mm", "螺母行程")],
            screw_frames, screw_generate, screw_bbox,
            "axis (z = 0 at one end, +Z along the screw), thread_start, end_a / end_b (journal mid-points: mate a bearing_unit's axis "
            "coaxial; the journal must equal its bore), bottom / top end faces. Thread dimensions only from GB/T 5796.3 table 6-1-8; "
            "length and journals are user dimensions. Single-start right hand, maximum material profile without root radii; "
            "plain journals (no shoulders, keyways or lock-nut threads). stroke_mm checks nut travel along the threaded length.",
            conflicts=screw_conflicts, looked_up=screw_looked_up),
        "trapezoidal_nut": M("GB/T 5796 trapezoidal nut (plain bronze sleeve)", [
            thread(), P("length_mm", "螺母长度 H", required=True, options=_length_options),
            P("outer_diameter_mm", "螺母外径", required=True)],
            nut_frames, nut_generate, nut_bbox,
            "axis (z = 0 at the nut's bottom face: mate coaxial to a trapezoidal_screw's axis with offset = nut position), centre, "
            "bottom / top. Internal thread from GB/T 5796.3; length and outside diameter are user dimensions (handbook ψ = H/d2 "
            "options only). Plain sleeve without a flange; engagement group from table 6-1-11; turns and ψ from table 13-1-4.",
            conflicts=nut_conflicts, looked_up=nut_looked_up),
    }
