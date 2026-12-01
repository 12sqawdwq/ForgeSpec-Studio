"""Fits and rectangular splines. Limit deviations come from GB/T 1800.2 (handbook tables 2-2-16 to 2-2-39;
shaft h derived from the GB/T 1800.1 IT values, es = 0, ei = -IT), spline sizes from GB/T 1144 table
6-3-40 and its tolerance zones from table 6-3-43.

Layouts, along +Z: a fitted pair's shaft runs from z = 0 to its length, the hub (bush, gear ring) sits
centred on it over the fit length. A spline joint likewise: the splined shaft from z = 0, the hub centred.
Simplified, labelled: hole and shaft are drawn at the nominal size (the fit lives in the deviations, not in
the solid); the spline runs the whole shaft length without run-out, and its chamfer C and fillet r are not
drawn.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
DEVIATIONS, SPLINE, SPLINE_TOL = "GB/T 1800.2", "GB/T 1144", "GB/T 1144 tolerances"
INTENTS = ("clearance", "transition", "interference")
FIT_TYPES = ("sliding", "close_sliding", "fixed")
USES = ("general", "precision")
# GB/T 1801 preferred fits (handbook table 2-2-43, marked ◤), offered when a zone is not in the tables
PREFERRED = {"clearance": ("H7/g6", "H7/f6", "H8/f7", "H7/h6", "H9/d9", "H11/c11"), "transition": ("H7/k6", "H7/n6"),
             "interference": ("H7/p6", "H7/s6", "H7/u6")}


def _ok(standard: str, key: Any) -> dict | None:
    r = library.get(standard, key)
    return r if r and r.get("status") != "unverified" else None


def deviation(zone: str, size: float) -> tuple[float, float] | None:
    """Upper and lower deviation (µm) of a tolerance zone at a nominal size: the range over < size <= to."""
    r = _ok(DEVIATIONS, zone)
    if r is None:
        return None
    hit = next((x for x in r["ranges"] if x[0] < size <= x[1]), None)
    return (hit[2], hit[3]) if hit else None


def fit(size: float, hole: str, shaft: str) -> dict | None:
    """Limit clearances of hole/shaft at a size (negative = interference) and the kind of fit."""
    h, s = deviation(hole, size), deviation(shaft, size)
    if h is None or s is None or not hole[:1].isupper() or not shaft[:1].islower():
        return None
    cmax, cmin = h[0] - s[1], h[1] - s[0]
    kind = "clearance" if cmin >= 0 else "interference" if cmax <= 0 else "transition"
    return {"ES": h[0], "EI": h[1], "es": s[0], "ei": s[1], "max_clearance": cmax, "min_clearance": cmin, "kind": kind,
            "label": f"{hole}/{shaft}"}


def _fmt_fit(f: dict) -> str:
    if f["kind"] == "interference":
        return f"interference {-f['max_clearance']:g}..{-f['min_clearance']:g} µm"
    if f["kind"] == "clearance":
        return f"clearance {f['min_clearance']:g}..{f['max_clearance']:g} µm"
    return f"clearance {f['max_clearance']:g} µm to interference {-f['min_clearance']:g} µm"


# ---- fitted pair -------------------------------------------------------------------------------------

def _zones(v: Values) -> tuple[str, str]:
    return str(v.get("hole_zone") or "H7").strip(), str(v.get("shaft_zone") or "").strip()


def pair_fit(v: Values) -> dict | None:
    if v.get("nominal_diameter_mm") is None:
        return None
    hole, shaft = _zones(v)
    return fit(float(v["nominal_diameter_mm"]), hole, shaft)


def _fit_options(size: float, intent: str | None) -> list[tuple[str, str, bool]]:
    kinds = [intent] if intent in PREFERRED else list(PREFERRED)
    out = [p for k in kinds for p in PREFERRED[k] if (f := fit(size, *p.split("/"))) and (intent is None or f["kind"] == intent)]
    return [(f"{p}（{_fmt_fit(fit(size, *p.split('/')))}）", p.split("/")[1], i == 0) for i, p in enumerate(out[:4])]


def pair_problems(v: Values) -> list[str]:
    """Self-checks: both zones exist at this size in GB/T 1800.2, the fit is of the stated intent, the hub
    wall is positive and the shaft carries the whole fit length."""
    f, out = pair_fit(v), []
    hole, shaft = _zones(v)
    if f is None:
        return [f"{hole}/{shaft} has no limit deviations at Ø{v.get('nominal_diameter_mm')} in GB/T 1800.2"]
    intent = v.get("fit_intent")
    if intent and f["kind"] != intent:
        out.append(f"{hole}/{shaft} is a {f['kind']} fit ({_fmt_fit(f)}), not {intent}")
    if float(v["hub_outer_diameter_mm"]) <= float(v["nominal_diameter_mm"]):
        out.append("hub outer diameter is not larger than the bore")
    if _shaft_length(v) < float(v["fit_length_mm"]) - 1e-9:
        out.append("shaft shorter than the fit length")
    return out


def _shaft_length(v: Values) -> float:
    return float(v.get("shaft_length_mm") or 2 * float(v["fit_length_mm"]))


def _pair_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if v.get("nominal_diameter_mm") is None or not _zones(v)[1]:
        return []
    size, (hole, shaft) = float(v["nominal_diameter_mm"]), _zones(v)
    intent = v.get("fit_intent")
    if deviation(hole, size) is None or not hole[:1].isupper():
        return [("hole_zone", f"GB/T 1800.2 没有 Ø{size:g} 的孔公差带 {hole}（手册收录孔 H 的极限偏差）",
                 [(z, z, i == 0) for i, z in enumerate(("H7", "H8", "H6")) if deviation(z, size)])]
    if deviation(shaft, size) is None or not shaft[:1].islower():
        return [("shaft_zone", f"GB/T 1800.2 没有 Ø{size:g} 的轴公差带 {shaft}（表 2-2-27~2-2-39）", _fit_options(size, intent))]
    f = fit(size, hole, shaft)
    if intent and f["kind"] != intent:
        return [("shaft_zone", f"{hole}/{shaft} 在 Ø{size:g} 为{ {'clearance': '间隙', 'transition': '过渡', 'interference': '过盈'}[f['kind']] }配合（{_fmt_fit(f)}），"
                 f"不是要求的{ {'clearance': '间隙', 'transition': '过渡', 'interference': '过盈'}[intent] }配合", _fit_options(size, intent))]
    if v.get("shaft_length_mm") and float(v["shaft_length_mm"]) < float(v.get("fit_length_mm") or 0):
        return [("shaft_length_mm", f"轴长 {float(v['shaft_length_mm']):g} mm 短于配合长度 {float(v['fit_length_mm']):g} mm", [])]
    return []


def pair_frames(v: Values):
    ls, lf = _shaft_length(v), float(v["fit_length_mm"])
    z0 = (ls - lf) / 2
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "shaft_start": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "shaft_end": ("plane", [Frame((0, 0, ls), UP, PX)]), "hub_bottom": ("plane", [Frame((0, 0, z0), DOWN, PX)]),
            "hub_top": ("plane", [Frame((0, 0, z0 + lf), UP, PX)])}


def pair_gen(v: Values):
    from build123d import Align, Compound, Cylinder, Pos

    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    d, od, ls, lf = float(v["nominal_diameter_mm"]), float(v["hub_outer_diameter_mm"]), _shaft_length(v), float(v["fit_length_mm"])
    shaft = Cylinder(d / 2, ls, align=mn)
    hub = Pos(0, 0, (ls - lf) / 2) * (Cylinder(od / 2, lf, align=mn) - Cylinder(d / 2, lf, align=mn))
    return Compound([shaft, hub])


def pair_bbox(v: Values):
    od = max(float(v["hub_outer_diameter_mm"]), float(v["nominal_diameter_mm"]))
    return od, od, max(_shaft_length(v), float(v["fit_length_mm"]))


def pair_looked_up(v: Values) -> list[tuple]:
    f = pair_fit(v)
    if f is None:
        return []
    size, (hole, shaft) = float(v["nominal_diameter_mm"]), _zones(v)
    rule = f"GB/T 1800.2 Ø{size:g}"
    out = [("fit", "配合代号", f"Ø{size:g} {hole}/{shaft}", None, f"{f['kind']} fit; {_fmt_fit(f)}"),
           ("hole_deviations_um", f"孔 {hole} 偏差 ES/EI", f"{f['ES']:+g}/{f['EI']:+g}", "µm", f"{rule} {hole}"),
           ("shaft_deviations_um", f"轴 {shaft} 偏差 es/ei", f"{f['es']:+g}/{f['ei']:+g}", "µm", f"{rule} {shaft}" + (" (es = 0, ei = -IT, GB/T 1800.1)" if shaft[0] == "h" else "")),
           ("max_clearance_um", "最大间隙（负为最大过盈）", f["max_clearance"], "µm", "ES - ei"),
           ("min_clearance_um", "最小间隙（负为最小过盈）", f["min_clearance"], "µm", "EI - es"),
           ("fit_kind", "配合类别", f["kind"], None, "clearance if EI - es >= 0, interference if ES - ei <= 0")]
    if not v.get("shaft_length_mm"):
        out.append(("shaft_length_mm", "轴长", _shaft_length(v), "mm", "2 x fit length (default)"))
    return out


# ---- rectangular spline --------------------------------------------------------------------------

def _designation(v: Values) -> str:
    return str(v.get("designation") or "").replace("×", "x").replace("X", "x").replace(" ", "")


def spline_row(v: Values) -> dict | None:
    if _designation(v):
        return _ok(SPLINE, _designation(v))
    if v.get("minor_diameter_mm") is None:
        return None
    series = str(v.get("series") or "medium")
    return next((r for r in library.rows(SPLINE) if r.get("status") != "unverified" and r["series"] == series and r["d"] == float(v["minor_diameter_mm"])), None)


def spline_zones(v: Values) -> dict | None:
    key = f"{v.get('use') or 'general'}/{v.get('fit_type') or 'sliding'}"
    if (v.get("use") or "general") == "precision":
        key += f"/{v.get('hub_minor_zone') or 'H6'}"
    return _ok(SPLINE_TOL, key)


def _slot_zone(v: Values, z: dict) -> str:
    return z["hole_B_hardened"] if v.get("hub_heat_treated") == "yes" else z["hole_B"]


def spline_fits(v: Values) -> dict | None:
    """Fits of minor diameter (centring), major diameter and key width from the zones of table 6-3-43."""
    r, z = spline_row(v), spline_zones(v)
    if r is None or z is None:
        return None
    fs = {"d": fit(r["d"], z["hole_d"], z["shaft_d"]), "D": fit(r["D"], z["hole_D"], z["shaft_D"]), "B": fit(r["B"], _slot_zone(v, z), z["shaft_B"])}
    return None if any(f is None for f in fs.values()) else fs


def spline_label(v: Values) -> str:
    r, z = spline_row(v), spline_zones(v)
    return (f"{r['N']}x{r['d']:g}{z['hole_d']}/{z['shaft_d']}x{r['D']:g}{z['hole_D']}/{z['shaft_D']}x{r['B']:g}{_slot_zone(v, z)}/{z['shaft_B']} GB/T 1144-2001")


def spline_problems(v: Values) -> list[str]:
    """Self-checks: the size is a GB/T 1144 size of the stated series, the zones come from table 6-3-43,
    every fit has its limits in GB/T 1800.2, the minor diameter (centring) and key width never interfere for
    a sliding or close sliding joint, the hub wall clears the major diameter and the shaft carries the hub."""
    r = spline_row(v)
    if r is None:
        return [f"{_designation(v) or v.get('minor_diameter_mm')} is not a GB/T 1144 size (table 6-3-40)"]
    out = []
    if v.get("series") and v["series"] != r["series"]:
        out.append(f"{r['designation']} is a {r['series']} series size, not {v['series']}")
    fs = spline_fits(v)
    if fs is None:
        return out + ["no tolerance zones or limit deviations for this fit type (tables 6-3-43, GB/T 1800.2)"]
    if (v.get("fit_type") or "sliding") != "fixed":
        out += [f"{k} {fs[k]['label']} can interfere ({_fmt_fit(fs[k])})" for k in ("d", "B") if fs[k]["min_clearance"] < 0]
    if float(v["hub_outer_diameter_mm"]) <= r["D"]:
        out.append(f"hub outer diameter {float(v['hub_outer_diameter_mm']):g} does not clear the major diameter D {r['D']:g}")
    if float(v["hub_length_mm"]) > float(v["shaft_length_mm"]) + 1e-9:
        out.append("hub longer than the splined shaft")
    return out


def _spline_conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not _designation(v) and v.get("minor_diameter_mm") is None:
        return []
    r = spline_row(v)
    if r is None:
        want = float(v.get("minor_diameter_mm") or (_designation(v).split("x")[1] if _designation(v).count("x") == 3 else 26))
        near = sorted((x for x in library.rows(SPLINE) if x.get("status") != "unverified"), key=lambda x: (abs(x["d"] - want), x["series"] != (v.get("series") or "medium")))[:3]
        return [("designation", f"GB/T 1144 没有矩形花键 {_designation(v) or v.get('minor_diameter_mm')}（表 6-3-40），需取标准规格",
                 [(f"{x['designation'].replace('x', '×')}（{'轻' if x['series'] == 'light' else '中'}系列）", x["designation"], i == 0) for i, x in enumerate(near)])]
    if v.get("series") and v["series"] != r["series"]:
        other = next((x for x in library.rows(SPLINE) if x["d"] == r["d"] and x["series"] == v["series"]), None)
        opts = [(f"{r['designation'].replace('x', '×')}，{'轻' if r['series'] == 'light' else '中'}系列", r["series"], True)]
        msg = f"{r['designation'].replace('x', '×')} 是 GB/T 1144 {'轻' if r['series'] == 'light' else '中'}系列规格（表 6-3-40）"
        if other:
            msg += f"；{'轻' if v['series'] == 'light' else '中'}系列小径 {r['d']:g} 的规格为 {other['designation'].replace('x', '×')}"
            opts.append((f"{other['designation'].replace('x', '×')}（{'轻' if v['series'] == 'light' else '中'}系列，改规格）", v["series"], False))
        return [("series", msg, opts)]
    if spline_zones(v) is None:
        return [("hub_minor_zone", "精密传动用内花键小径公差带只有 H5、H6（表 6-3-43）", [("H6", "H6", True), ("H5", "H5", False)])]
    if v.get("hub_outer_diameter_mm") is not None and float(v["hub_outer_diameter_mm"]) <= r["D"]:
        return [("hub_outer_diameter_mm", f"花键毂外径须大于大径 D = {r['D']:g} mm", _hub_options(v))]
    if v.get("hub_length_mm") and v.get("shaft_length_mm") and float(v["hub_length_mm"]) > float(v["shaft_length_mm"]):
        return [("hub_length_mm", f"花键毂长 {float(v['hub_length_mm']):g} mm 大于花键轴长 {float(v['shaft_length_mm']):g} mm", [])]
    return []


def _hub_options(v: Values) -> list[tuple[str, str, bool]]:
    r = spline_row(v)
    if r is None:
        return []
    xs = [math.ceil(r["D"] * k / 5) * 5 for k in (1.5, 1.8, 2.0)]
    return [(f"{x:g} mm", f"{x:g}", i == 0) for i, x in enumerate(dict.fromkeys(xs))]


def _spline(v: Values) -> dict:
    r = spline_row(v)
    if r is None:
        raise ValueError(f"no GB/T 1144 spline {_designation(v) or v.get('minor_diameter_mm')}")
    return r


def spline_frames(v: Values):
    ls, lh = float(v["shaft_length_mm"]), float(v["hub_length_mm"])
    z0 = (ls - lh) / 2
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "shaft_start": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "shaft_end": ("plane", [Frame((0, 0, ls), UP, PX)]), "hub_bottom": ("plane", [Frame((0, 0, z0), DOWN, PX)]),
            "hub_top": ("plane", [Frame((0, 0, z0 + lh), UP, PX)])}


def _profile(r: dict):
    """Cross section of the external spline: minor circle plus N keys of width B out to the major circle."""
    from build123d import Align, Circle, Rectangle, Rot

    keys = Circle(r["d"] / 2)
    for i in range(r["N"]):
        keys += Rot(0, 0, 360 * i / r["N"]) * Rectangle(r["B"], r["D"] / 2, align=(Align.CENTER, Align.MIN))
    return keys & Circle(r["D"] / 2)


def spline_gen(v: Values):
    from build123d import Align, Compound, Cylinder, Pos, extrude

    r = _spline(v)
    ls, lh, od = float(v["shaft_length_mm"]), float(v["hub_length_mm"]), float(v["hub_outer_diameter_mm"])
    prof = _profile(r)
    shaft = extrude(prof, ls)
    hub = Pos(0, 0, (ls - lh) / 2) * (Cylinder(od / 2, lh, align=(Align.CENTER, Align.CENTER, Align.MIN)) - extrude(prof, lh))
    return Compound([shaft, hub])


def spline_bbox(v: Values):
    r = _spline(v)
    od = max(float(v["hub_outer_diameter_mm"]), r["D"])
    return od, od, float(v["shaft_length_mm"])


def spline_looked_up(v: Values) -> list[tuple]:
    r = spline_row(v)
    if r is None:
        return []
    rule = f"GB/T 1144 {r['designation'].replace('x', '×')} ({r['series']} series, table 6-3-40)"
    out = [("designation", "规格 N×d×D×B", r["designation"], None, rule), ("series", "系列", r["series"], None, rule),
           ("keys", "键数 N", r["N"], None, rule), ("minor_diameter_mm", "小径 d", r["d"], "mm", rule), ("major_diameter_mm", "大径 D", r["D"], "mm", rule),
           ("key_width_mm", "键宽 B", r["B"], "mm", rule), ("chamfer_mm", "倒角 C", r["C"], "mm", rule), ("fillet_mm", "圆角 r", r["r"], "mm", rule)]
    fs = spline_fits(v)
    if fs:
        out.append(("spline_pair", "花键副标记", spline_label(v), None, f"zones from table 6-3-43 ({v.get('use') or 'general'}, {v.get('fit_type') or 'sliding'})"))
        out += [(f"{k}_fit", f"{k} 配合", fs[k]["label"], None, f"GB/T 1800.2: {_fmt_fit(fs[k])}") for k in ("d", "D", "B")]
    return out


def specs(P, M) -> dict[str, Any]:
    return {
        "fitted_pair": M("Shaft and hub with an ISO fit (GB/T 1800.2 limit deviations)", [
            P("nominal_diameter_mm", "公称直径", required=True), P("hole_zone", "孔公差带", None, "str", default="H7"),
            P("shaft_zone", "轴公差带", None, "str", required=True, options=lambda v: _fit_options(float(v.get("nominal_diameter_mm") or 40), v.get("fit_intent"))),
            P("fit_intent", "配合要求（间隙/过渡/过盈）", None, "str", choices=INTENTS),
            P("fit_length_mm", "配合长度", required=True), P("hub_outer_diameter_mm", "轮毂/轴套外径", required=True,
              options=lambda v: [(f"{x:g} mm", f"{x:g}", i == 0) for i, x in enumerate(dict.fromkeys(math.ceil(float(v.get("nominal_diameter_mm") or 40) * k / 5) * 5 for k in (1.5, 1.8, 2.0)))]),
            P("shaft_length_mm", "轴长（默认 2 倍配合长度）")],
            pair_frames, pair_gen, pair_bbox,
            "axis (z = 0 at the shaft start, +Z along the shaft), shaft_start, shaft_end, hub_bottom, hub_top (the hub is centred on the shaft); "
            "limit deviations, clearances or interferences and the fit kind come from GB/T 1800.2",
            conflicts=_pair_conflicts, looked_up=pair_looked_up),
        "spline_joint": M("Rectangular spline shaft and hub (GB/T 1144)", [
            P("designation", "规格 N×d×D×B", None, "str", required=lambda v: v.get("minor_diameter_mm") is None),
            P("series", "系列（轻/中）", None, "str", choices=("light", "medium")), P("minor_diameter_mm", "小径 d（按系列查规格）"),
            P("use", "用途", None, "str", default="general", choices=USES), P("fit_type", "装配型式", None, "str", default="sliding", choices=FIT_TYPES),
            P("hub_heat_treated", "花键毂拉削后热处理（槽宽公差带 H11）", None, "str", default="no", choices=("no", "yes")),
            P("hub_minor_zone", "精密传动内花键小径公差带（H5/H6）", None, "str"),
            P("shaft_length_mm", "花键轴长", required=True), P("hub_length_mm", "花键毂长", required=True),
            P("hub_outer_diameter_mm", "花键毂外径", required=True, options=_hub_options)],
            spline_frames, spline_gen, spline_bbox,
            "axis (z = 0 at the shaft start, +Z along the shaft), shaft_start, shaft_end, hub_bottom, hub_top (the hub is centred); "
            "N, d, D, B, C, r from GB/T 1144 table 6-3-40, the zones of d, D and B from table 6-3-43 and their limits from GB/T 1800.2",
            conflicts=_spline_conflicts, looked_up=spline_looked_up),
    }
