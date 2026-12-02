"""Lubrication accessories screwed into a housing wall. Every table dimension comes from the standards
library: JB/ZQ 4444 hexagon socket drain plugs (table 21-8-93), JB/T 7941.2 screw-in round oil gauges
(table 11-1-5) and JB/T 7940.3 screw-cap grease cups (table 11-1-2). The other lubrication tables
(JB/T 7940.1 grease nipples, JB/T 7941.1 press-fit gauges, the G-thread gearbox plugs of table 17-1-15)
are datasets only: the library has no pipe thread table to cut a G port from.

Layouts: a fitting's z = 0 is its seat on the wall, +Z out of the wall, the thread runs down to -l (an
oil gauge to -8, the table's minimum screw-in depth). A housing_wall is a plate on z = 0..t with its
ports in a row along X, entering from the top face.

Simplified, labelled: threads are plain cylinders at the major diameter and ports are drilled at the
major diameter, so a fitting fills its port without overlap; a plug is a d1 head with an S socket, a
gauge a hexagon S under a D head with the d sight window recessed 1 mm, a cup a hexagon S (no taller than h - H), a
neck of 0.6 D where h - H leaves room and a cylindrical D cap of height H (also for type B,
whose actual cap is hexagonal); seal rings and grooves are not drawn.
"""

from __future__ import annotations

import math
from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
PLUG, GAUGE, CUP = "JB/ZQ 4444", "JB/T 7941.2", "JB/T 7940.3"
KINDS = ("drain_plug", "oil_gauge", "oil_cup")
PORTS = {"drain_plug": "drain_port", "oil_gauge": "gauge_port", "oil_cup": "cup_port"}
PORT_PARAMS = {"drain_port": "drain_thread", "gauge_port": "gauge_thread", "cup_port": "cup_thread"}
MIN_THREADS = 4  # engineering practice, labelled: at least four pitches engaged in the wall


def _ok(standard: str) -> list[dict]:
    return [r for r in library.rows(standard) if r.get("status") != "unverified"]


def thread_key(text: Any) -> str:
    return str(text or "").upper().replace("×", "X").replace(" ", "").replace("X", "x")


def metric(thread: str) -> dict | None:
    """GB/T 196 row of a metric thread such as M16x1.5."""
    r = library.get("GB/T 196", thread_key(thread))
    return r if r and r.get("status") != "unverified" else None


def kind(v: Values) -> str:
    return str(v.get("fitting") or "drain_plug")


def fitting_row(v: Values) -> dict | None:
    k, th = kind(v), thread_key(v.get("thread"))
    if k == "drain_plug":
        return next((r for r in _ok(PLUG) if r["designation"] == th and r["thread"] == "metric"), None)
    if k == "oil_gauge":
        rows = _ok(GAUGE)
        if v.get("sight_diameter_mm"):
            rows = [r for r in rows if r["d"] == float(v["sight_diameter_mm"])]
        if th:
            rows = [r for r in rows if r["d0"] == th]
        return rows[0] if rows and (th or v.get("sight_diameter_mm")) else None
    rows = _ok(CUP)
    if v.get("capacity_cm3"):
        rows = [r for r in rows if r["capacity_cm3"] == float(v["capacity_cm3"])]
    if th:
        rows = [r for r in rows if r["d"] == th]
    return rows[0] if rows and (th or v.get("capacity_cm3")) else None


def dims(v: Values) -> dict:
    """Thread, engagement length and drawing sizes of a fitting from its table row."""
    r, k = fitting_row(v), kind(v)
    if r is None:
        raise ValueError(f"no {k} for thread {v.get('thread')}")
    if k == "drain_plug":
        return {"row": r, "standard": PLUG, "thread": r["designation"], "l": r["l"], "head_d": r["d1"], "head_h": r["L"] - r["l"], "S": r["S"]}
    if k == "oil_gauge":
        return {"row": r, "standard": GAUGE, "thread": r["d0"], "l": r["engagement_min"], "head_d": r["D"], "head_h": r["H"], "S": r["S"]}
    cap_d = r["D_A"] if str(v.get("cup_type") or "A") == "A" else r["D_B"]
    return {"row": r, "standard": CUP, "thread": r["d"], "l": r["l"], "head_d": cap_d, "head_h": r["h"], "S": r["S"]}


def _options(v: Values) -> list[tuple[str, str, bool]]:
    k = kind(v)
    threads = ([r["designation"] for r in _ok(PLUG) if r["thread"] == "metric"] if k == "drain_plug"
               else [r["d0"] for r in _ok(GAUGE)] if k == "oil_gauge" else [r["d"] for r in _ok(CUP)])
    want = (metric(v.get("thread") or "") or {"d": 16.0})["d"]
    near = sorted(dict.fromkeys(threads), key=lambda t: abs(metric(t)["d"] - want))[:3]
    return [(t, t, i == 0) for i, t in enumerate(near)]


def _fitting_conflicts(v: Values) -> list[tuple[str, str, list]]:
    k, th = kind(v), thread_key(v.get("thread"))
    std = {"drain_plug": PLUG, "oil_gauge": GAUGE, "oil_cup": CUP}[k]
    if not th and not v.get("sight_diameter_mm") and not v.get("capacity_cm3"):
        return [("thread", f"{std} 需要螺纹规格", _options(v))]
    if th.startswith("G"):
        return [("thread", f"管螺纹 {th} 无螺纹表可开孔（库中没有 GB/T 7307），请用米制细牙螺纹", _options(v))]
    if fitting_row(v) is None:
        return [("thread", f"{std} 没有螺纹 {th or '—'}" + (f"、容量 {v['capacity_cm3']} cm³" if v.get("capacity_cm3") else ""), _options(v))]
    if k == "oil_cup" and str(v.get("cup_type") or "A") == "A" and fitting_row(v)["D_A"] is None:
        return [("cup_type", f"{CUP} {fitting_row(v)['designation']} cm³ 只有 B 型", [("B 型（六角盖）", "B", True)])]
    return []


def _fitting_looked_up(v: Values) -> list[tuple]:
    if fitting_row(v) is None or _fitting_conflicts(v):
        return []
    x, r = dims(v), fitting_row(v)
    rule = f"{x['standard']} {r['designation']}"
    out = [("fitting_standard", "标准", x["standard"], None, rule), ("thread", "连接螺纹", x["thread"], None, rule),
           ("thread_length_mm", "旋入长度", x["l"], "mm", rule + (" (8 min)" if kind(v) == "oil_gauge" else "")),
           ("head_diameter_mm", "头部直径", x["head_d"], "mm", rule), ("height_mm", "外露高度", x["head_h"], "mm", rule), ("hex_mm", "六角对边 S", x["S"], "mm", rule)]
    if kind(v) == "oil_gauge":
        out.append(("sight_diameter_mm", "视孔 d", r["d"], "mm", rule))
    if kind(v) == "oil_cup":
        out.append(("capacity_cm3", "最小容量", r["capacity_cm3"], "cm3", rule))
    return out


def fitting_frames(v: Values):
    x = dims(v)
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "seat": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, x["head_h"]), UP, PX)])}


def fitting_gen(v: Values):
    from build123d import Align, Cylinder, Pos, RegularPolygon, extrude

    x, k = dims(v), kind(v)
    d = metric(x["thread"])["d"]
    mn, mx = (Align.CENTER, Align.CENTER, Align.MIN), (Align.CENTER, Align.CENTER, Align.MAX)
    body = Cylinder(d / 2, x["l"], align=mx)
    hexagon = lambda s, h: extrude(RegularPolygon(s / math.sqrt(3), 6), h)  # noqa: E731 - local shape
    r = x["row"]
    if k == "drain_plug":
        body += Cylinder(x["head_d"] / 2, x["head_h"], align=mn)
        body -= Pos(0, 0, x["head_h"] - r["t_min"]) * hexagon(x["S"], r["t_min"] + 1)
    elif k == "oil_gauge":
        body += hexagon(x["S"], r["h"]) + Pos(0, 0, r["h"]) * Cylinder(x["head_d"] / 2, x["head_h"] - r["h"], align=mn)
        body -= Pos(0, 0, x["head_h"] - 1) * Cylinder(r["d"] / 2, 2, align=mn)
    else:
        neck = r["h"] - r["H"]
        body += hexagon(x["S"], min(r["h1"], neck))
        if neck > r["h1"]:
            body += Pos(0, 0, r["h1"]) * Cylinder(0.3 * x["head_d"], neck - r["h1"], align=mn)
        body += Pos(0, 0, neck) * Cylinder(x["head_d"] / 2, r["H"], align=mn)
        body -= Pos(0, 0, -x["l"] - 1) * Cylinder(r["d1"] / 2, x["l"] + neck + 1, align=mn)
    return body


def fitting_bbox(v: Values):
    x = dims(v)
    corners = 2 * x["S"] / math.sqrt(3) if kind(v) != "drain_plug" else 0.0
    return max(x["head_d"], corners), max(x["head_d"], x["S"] if kind(v) != "drain_plug" else 0.0), x["l"] + x["head_h"]


def ports(v: Values) -> list[tuple[str, str]]:
    return [(name, thread_key(v[p])) for name, p in PORT_PARAMS.items() if v.get(p)]


def _wall_holes(v: Values) -> dict:
    from .engine import HoleSet

    ps, L, t = ports(v), float(v["length_mm"]), float(v["thickness_mm"])
    out = {}
    for i, (name, th) in enumerate(ps):
        x = -L / 2 + L * (i + 1) / (len(ps) + 1)
        out[name] = HoleSet([((x, 0.0, t), (0.0, 0.0, -1.0))], t, th, "clearance", metric(th)["d"])
    return out


def wall_frames(v: Values):
    from .engine import hole_frames_of
    from .mechanisms import box_faces

    t = float(v["thickness_mm"])
    return {**box_faces(float(v["length_mm"]), float(v["width_mm"]), 0.0, t), "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            **hole_frames_of(_wall_holes(v))}


def wall_gen(v: Values):
    from build123d import Align, Box

    from .engine import drill

    body = Box(float(v["length_mm"]), float(v["width_mm"]), float(v["thickness_mm"]), align=(Align.CENTER, Align.CENTER, Align.MIN))
    for holes in _wall_holes(v).values():
        body = drill(body, holes)
    return body


def wall_bbox(v: Values):
    return float(v["length_mm"]), float(v["width_mm"]), float(v["thickness_mm"])


def _wall_conflicts(v: Values) -> list[tuple[str, str, list]]:
    for name, th in ports(v):
        if metric(th) is None:
            p = PORT_PARAMS[name]
            return [(p, f"螺纹 {th} 不在 GB/T 196 米制螺纹表中（管螺纹无表可开孔）", _options({"fitting": next(k for k, n in PORTS.items() if n == name), "thread": "M16x1.5"}))]
    return []


def port_problems(fitting: Values, wall: Values, port: str) -> tuple[list[str], str]:
    """Problems of a fitting screwed into a wall port: same thread, the port meant for this fitting, and
    the wall deep enough (an oil gauge its table's 8 mm, a plug or cup four pitches, labelled)."""
    x, k = dims(fitting), kind(fitting)
    th = dict(ports(wall)).get(port)
    t = float(wall["thickness_mm"])
    p = []
    if th != x["thread"]:
        p.append(f"{x['standard']} thread {x['thread']} in a {th} port")
    if PORTS[k] != port:
        p.append(f"a {k} in the {port}")
    m = metric(x["thread"])
    need = x["l"] if k == "oil_gauge" else MIN_THREADS * m["pitch"]
    engaged = min(x["l"], t)
    if engaged < need - 1e-9:
        p.append(f"engaged {engaged:g} mm < {need:g} mm" + (" (table: 8 min)" if k == "oil_gauge" else f" ({MIN_THREADS} pitches)"))
    return p, f"{x['standard']} {x['row']['designation']} ({x['thread']}) in {port} {th}, wall {t:g} mm, engaged {engaged:g} mm (need {need:g})"


def specs(P, M) -> dict[str, Any]:
    return {
        "lube_fitting": M("Lubrication fitting: drain plug (JB/ZQ 4444), screw-in oil gauge (JB/T 7941.2) or screw-cap grease cup (JB/T 7940.3)", [
            P("fitting", "附件类型", None, "str", default="drain_plug", choices=KINDS), P("thread", "连接螺纹（如 M16x1.5）", None, "str", options=_options),
            P("sight_diameter_mm", "油标视孔 d"), P("capacity_cm3", "油杯最小容量", "cm3"),
            P("cup_type", "油杯型式（A 滚花盖 / B 六角盖）", None, "str", default="A", choices=("A", "B"))],
            fitting_frames, fitting_gen, fitting_bbox,
            "axis (z = 0 at the seat, +Z out of the wall, thread down to -l: mate coaxial to a housing_wall's drain_port, gauge_port or "
            "cup_port), seat, top; every dimension from JB/ZQ 4444, JB/T 7941.2 or JB/T 7940.3 by thread (or sight hole, capacity)",
            conflicts=_fitting_conflicts, looked_up=_fitting_looked_up),
        "housing_wall": M("Housing wall with tapped ports for a drain plug, oil gauge and grease cup", [
            P("length_mm", "长度", required=True), P("width_mm", "宽度", required=True), P("thickness_mm", "壁厚", required=True),
            P("drain_thread", "放油螺塞螺纹", None, "str"), P("gauge_thread", "油标螺纹", None, "str"), P("cup_thread", "油杯螺纹", None, "str")],
            wall_frames, wall_gen, wall_bbox,
            "drain_port, gauge_port, cup_port (one port each, in a row along X on the top face z = thickness: mate a lube_fitting's axis "
            "coaxial), top, bottom, mount, front/back/left/right; ports are cut at the thread's major diameter",
            holes=_wall_holes, hole_names=tuple(PORT_PARAMS), conflicts=_wall_conflicts),
    }
