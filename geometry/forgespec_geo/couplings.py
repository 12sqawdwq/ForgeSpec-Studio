"""Shaft coupling families. Every table dimension comes from the standards library (GB/T 5843 rigid
flange couplings, GB/T 4323 pin and bush couplings, GB/T 5272 jaw couplings); the size follows from
the shaft bores and the torque, and the analysis raises a conflict when the standard has no row.

All couplings share one layout: half A (bore d) spans z = 0..L, half B (bore d2, default d) spans
z = L+gap..L+gap+L2, axis along Z. Both bores must be listed for the same size."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]


@dataclass(frozen=True)
class Table:
    standard: str
    short_hole: str  # hole_type value for the short hole length
    short_key: str  # its column
    gap_key: str | None  # column of the gap between the halves; None: the halves touch


TABLES = {
    "flange_coupling": Table("GB/T 5843", "J1", "L_J1", None),
    "pin_bush_coupling": Table("GB/T 4323", "J", "L_J", "s"),
    "jaw_coupling": Table("GB/T 5272", "J1", "L_J1", "gap"),
}


def _rows(t: Table) -> list[dict]:
    return [r for r in library.rows(t.standard) if r.get("status") != "unverified"]


def _bore2(v: Values) -> float:
    return float(v.get("second_bore_diameter_mm") or v.get("bore_diameter_mm") or 0)


def row(family: str, v: Values, bore: float | None = None) -> dict | None:
    """The row for the size and bore (half A's unless given). Without a size: the smallest size that
    takes both bores and carries the torque, if one is given."""
    t = TABLES[family]
    d = float(v.get("bore_diameter_mm") or 0) if bore is None else bore
    torque = float(v.get("torque_Nm") or 0)
    both = {r["size"] for r in _rows(t) if r["d"] == _bore2(v)}
    rows = [r for r in _rows(t) if r["d"] == d and r["T_Nm"] >= torque and r["size"] in both]
    if v.get("size"):
        rows = [r for r in rows if r["size"] == str(v["size"]).upper()]
    return min(rows, key=lambda r: r["T_Nm"], default=None)


def dims(family: str, v: Values) -> dict:
    t = TABLES[family]
    r = row(family, v)
    if r is None:
        raise ValueError(f"{t.standard} has no {v.get('size') or 'size'} for a {v.get('bore_diameter_mm')} mm bore")
    short = v.get("hole_type") == t.short_hole
    r2 = row(family, {**v, "size": r["size"]}, _bore2(v))
    return {**r, "L": r[t.short_key] if short else r["L_Y"], "L2": r2[t.short_key] if short else r2["L_Y"], "d2": r2["d"],
            "gap": float(r[t.gap_key]) if t.gap_key else 0.0}


def _size_options(family: str):
    def options(v: Values) -> list[tuple[str, str, bool]]:
        d = float(v.get("bore_diameter_mm") or 0)
        sizes = list(dict.fromkeys(r["size"] for r in _rows(TABLES[family]) if not d or r["d"] == d))
        best = (row(family, {**v, "size": None}) or {}).get("size")
        return [(s, s, s == best) for s in sizes[:4]]
    return options


def _bore_options(family: str):
    def options(v: Values) -> list[tuple[str, str, bool]]:
        want = float(v.get("bore_diameter_mm") or 30)
        bores = sorted({r["d"] for r in _rows(TABLES[family]) if not v.get("size") or r["size"] == str(v["size"]).upper()},
                       key=lambda d: abs(d - want))[:3]
        return [(f"{d:g} mm", f"{d:g}", i == 0) for i, d in enumerate(bores)]
    return options


def _conflicts(family: str):
    std = TABLES[family].standard

    def conflicts(v: Values) -> list[tuple[str, str, list]]:
        if not v.get("bore_diameter_mm") or row(family, v):
            return []
        d = float(v["bore_diameter_mm"])
        if v.get("size") and row(family, {**v, "size": None, "torque_Nm": None}):
            return [("size", f"{std} {v['size']} 没有 {d:g} mm 的轴孔", _size_options(family)({**v, "size": None}))]
        if v.get("torque_Nm") and row(family, {**v, "torque_Nm": None, "size": None}):
            return [("torque_Nm", f"{std} 中能装 {d:g} mm 轴孔的型号都传不了 {v['torque_Nm']} N·m", [])]
        if v.get("second_bore_diameter_mm") and row(family, {**v, "second_bore_diameter_mm": None, "size": None, "torque_Nm": None}):
            return [("second_bore_diameter_mm", f"{std} 中没有同时装 {d:g} mm 和 {_bore2(v):g} mm 轴孔的型号", [])]
        return [("bore_diameter_mm", f"{std} 没有 {d:g} mm 的轴孔，需取标准孔径", _bore_options(family)(v))]
    return conflicts


def _looked_up(family: str):
    def looked_up(v: Values) -> list[tuple]:
        r = row(family, v)
        if r is None:
            return []
        rule = f"{TABLES[family].standard} {r['designation']}"
        x = dims(family, v)
        out = [("size", "型号", r["size"], None, rule + ("" if v.get("size") else " (smallest size for the bore and torque)")),
               ("hole_length_mm", "轴孔长度 L", x["L"], "mm", f"{rule} {v.get('hole_type') or 'Y'}"),
               ("outer_diameter_mm", "外径 D", r["D"], "mm", rule), ("nominal_torque_Nm", "公称转矩", r["T_Nm"], "N·m", rule),
               ("max_speed_rpm", "许用转速", r["n_max_rpm"], "r/min", rule)]
        if x["d2"] != x["d"]:
            out.append(("second_hole_length_mm", "另一端轴孔长度 L2", x["L2"], "mm", f"{TABLES[family].standard} {r['size']}-{x['d2']:g}"))
        if family == "flange_coupling":
            out += [("hub_diameter_mm", "轮毂外径 D1", r["D1"], "mm", rule), ("flange_width_mm", "凸缘厚 b", r["b"], "mm", rule)]
        elif family == "jaw_coupling":
            out += [("gap_mm", "弹性件间隙 L0-2L", r["gap"], "mm", rule), ("overall_length_LM_mm", "总长 L0（推荐孔长）", r["L0"], "mm", rule)]
            if r.get("star"):
                out.append(("bore_note", "轴孔说明", "marked * in the table", None, f"{rule}: see the handbook's note on starred bores"))
        else:
            out += [("flange_width_mm", "凸缘宽 b", r["b"], "mm", rule), ("gap_mm", "两半间隙 s", r["s"], "mm", rule),
                    ("pin_removal_mm", "柱销拆装空间 A", r["A"], "mm", rule)]
        return out
    return looked_up


def _frames(family: str):
    def frames(v: Values):
        x = dims(family, v)
        L, L2, gap = x["L"], x["L2"], x["gap"]
        seat = x["S"] / 2 if family == "flange_coupling" else 0.0  # GB/T 5843 S: shaft ends stop short of the joint
        return {
            # Where a shaft end sits: mate a shaft's top or bottom coincident here; the shaft runs out
            # through the hole for the full hole length.
            "shaft_a": ("plane", [Frame((0, 0, L - seat), DOWN, PX)]),
            "shaft_b": ("plane", [Frame((0, 0, L + gap + seat), UP, PX)]),
            "axis": ("axis", [Frame((0, 0, L + gap / 2), UP, PX)]),
            "end_a": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "end_b": ("plane", [Frame((0, 0, L + gap + L2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, L + gap + L2), UP, PX)]),
        }
    return frames


def _bbox(family: str):
    def bbox(v: Values):
        x = dims(family, v)
        return x["D"], x["D"], x["L"] + x["gap"] + x["L2"]
    return bbox


def _holes(body, n: int, pcd: float, dia: float, z: float, depth: float):
    from build123d import Align, Cylinder, Pos

    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        body -= Pos(pcd / 2 * math.cos(a), pcd / 2 * math.sin(a), z) * Cylinder(dia / 2, depth, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return body


def flange_gen(v: Values):
    """Two GB/T 5843 halves (D, D1, b, L from the table), flanges touching at z = L. Simplified,
    labelled: the table gives no bolt layout, so the bolt holes (bolt_count on the circle midway
    between hub and rim, diameter 0.06 D) are illustrative; the spigot is not modelled."""
    from build123d import Align, Cylinder, Location, Pos

    x = dims("flange_coupling", v)
    D, D1, b = x["D"], x["D1"], x["b"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)

    def half(L: float, d: float):
        h = Cylinder(D1 / 2, L - b, align=mn) + Pos(0, 0, L - b) * Cylinder(D / 2, b, align=mn)
        h = _holes(h, int(v.get("bolt_count") or 6), (D + D1) / 2, 0.06 * D, L - b, b)
        return h - Cylinder(d / 2, L, align=mn)

    L, L2 = x["L"], x["L2"]
    return half(L, x["d"]) + Location((0, 0, L + L2), (1, 0, 0), 180) * half(L2, x["d2"])


def pin_bush_gen(v: Values):
    """Two GB/T 4323 halves (D, b, s, L from the table) with the rubber-bushed pins of half A crossing
    the gap into half B. Simplified, labelled: the table gives no hub diameter or pin layout, so the
    hub (1.8 d, at most 0.6 D), the pin circle (0.72 D), pin diameter (0.08 D) and pin_count are
    illustrative."""
    from build123d import Align, Cylinder, Location, Pos

    x = dims("pin_bush_coupling", v)
    L, L2, D, b, s = x["L"], x["L2"], x["D"], x["b"], x["gap"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    hub = min(1.8 * max(x["d"], x["d2"]), 0.6 * D)
    pcd, pin, n = 0.72 * D, 0.08 * D, int(v.get("pin_count") or 6)
    half_a = Cylinder(hub / 2, L - b, align=mn) + Pos(0, 0, L - b) * Cylinder(D / 2, b, align=mn) - Cylinder(x["d"] / 2, L, align=mn)
    half_b = Cylinder(hub / 2, L2 - b, align=mn) + Pos(0, 0, L2 - b) * Cylinder(D / 2, b, align=mn) - Cylinder(x["d2"] / 2, L2, align=mn)
    half_b = _holes(half_b, n, pcd, 1.6 * pin, L - b, b)  # bush bores in the driven half
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        at = Pos(pcd / 2 * math.cos(a), pcd / 2 * math.sin(a), L)
        half_a += at * Cylinder(pin / 2, s + 0.8 * b, align=mn)  # pin through the gap
        half_a += at * Pos(0, 0, s) * Cylinder(0.78 * pin, 0.8 * b, align=mn)  # rubber bush, sits in half B's bore
    return half_a + Location((0, 0, L + s + L2), (1, 0, 0), 180) * half_b


def jaw_gen(v: Values):
    """Two GB/T 5272 LM hubs (D, hole lengths and the spider gap L0 - 2 L from the table) whose jaws
    interleave across the gap, with the spider between them. Simplified, labelled: the table gives no
    jaw count or shape, so each hub has jaw_count straight jaws of 0.8 times their share of the
    circle and the spider is a ring under the jaws plus petals between them."""
    from build123d import Align, Cylinder, Location, Pos, Rot, extrude, Polygon

    x = dims("jaw_coupling", v)
    L, L2, D, e = x["L"], x["L2"], x["D"], x["gap"]
    n = int(v.get("jaw_count") or 3)
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    r_in = max(x["d"], x["d2"]) / 2 + 0.12 * D  # spider ring inner radius: clear of the bores
    r_hub = D / 2

    def sector(r0, r1, a0, a1, z0, h):
        pts = [(r0 * math.cos(a0), r0 * math.sin(a0))] + [(r1 * math.cos(a0 + (a1 - a0) * k / 8), r1 * math.sin(a0 + (a1 - a0) * k / 8)) for k in range(9)] \
              + [(r0 * math.cos(a1), r0 * math.sin(a1))]
        return Pos(0, 0, z0) * extrude(Polygon(*pts, align=None), h)

    share = math.pi / n  # each jaw and each petal gets half of a jaw pitch
    body = Cylinder(r_hub, L, align=mn) - Cylinder(x["d"] / 2, L, align=mn)
    body += Pos(0, 0, L + e) * (Cylinder(r_hub, L2, align=mn) - Cylinder(x["d2"] / 2, L2, align=mn))
    for k in range(n):
        a = 2 * share * k
        body += sector(r_in + 0.5, r_hub, a - 0.4 * share, a + 0.4 * share, L, e)  # jaw of hub A
        body += sector(r_in + 0.5, r_hub, a + share - 0.4 * share, a + share + 0.4 * share, L, e)  # jaw of hub B
    body += Pos(0, 0, L) * (Cylinder(r_in + 0.5, e, align=mn) - Cylinder(r_in - 0.12 * D + 1, e, align=mn))  # spider ring
    return body


def specs(P, M) -> dict[str, Any]:
    def common(family: str):
        return [P("bore_diameter_mm", "轴孔直径", required=True, options=_bore_options(family)),
                P("size", "型号", None, "str", options=_size_options(family)), P("torque_Nm", "传递转矩", "N·m"),
                P("hole_type", "轴孔型式", None, "str", default="Y", choices=("Y", TABLES[family].short_hole)),
                P("second_bore_diameter_mm", "另一端轴孔直径")]

    seats = ("shaft_a / shaft_b: mate a shaft end (top or bottom) coincident here to insert it the full hole length; axis (centre); "
             "end_a at z=0, end_b at the far end; the size and every table dimension come from {} by bore (and torque)")
    return {
        "flange_coupling": M("Rigid flange coupling (GB/T 5843 GY/GYS/GYH)",
                             [*common("flange_coupling"), P("bolt_count", "螺栓数（示意）", None, "int", default=6)],
                             _frames("flange_coupling"), flange_gen, _bbox("flange_coupling"), seats.format("GB/T 5843"),
                             conflicts=_conflicts("flange_coupling"), looked_up=_looked_up("flange_coupling")),
        "pin_bush_coupling": M("Pin and bush flexible coupling (GB/T 4323 LT)",
                               [*common("pin_bush_coupling"), P("pin_count", "柱销数（示意）", None, "int", default=6)],
                               _frames("pin_bush_coupling"), pin_bush_gen, _bbox("pin_bush_coupling"), seats.format("GB/T 4323"),
                               conflicts=_conflicts("pin_bush_coupling"), looked_up=_looked_up("pin_bush_coupling")),
        "jaw_coupling": M("Jaw coupling with spider (GB/T 5272 LM)",
                          [*common("jaw_coupling"), P("jaw_count", "爪数（示意）", None, "int", default=3)],
                          _frames("jaw_coupling"), jaw_gen, _bbox("jaw_coupling"), seats.format("GB/T 5272"),
                          conflicts=_conflicts("jaw_coupling"), looked_up=_looked_up("jaw_coupling")),
    }
