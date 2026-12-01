"""O-ring glands. The groove width and depth come from GB/T 3452.3 by O-ring section and service,
the groove diameter from the bore (piston: d3 = d4 - 2t) or rod (rod gland: d6 = d5 + 2t), and the
recommended O-ring from GB/T 3452.1.

Selection rule, labelled (engineering practice, not a table of the standard): a piston O-ring is the
largest standard d1 that the groove stretches by at least 1 %, a rod O-ring the smallest standard d1
not under the rod diameter. The seal check (checks.py) reports squeeze and stretch.
"""

from __future__ import annotations

from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
SECTIONS = ("1.8", "2.65", "3.55", "5.3", "7")
SERVICES = ("hydraulic", "pneumatic", "static")
MIN_STRETCH = 0.01


def groove_row(v: Values) -> dict | None:
    return library.get("GB/T 3452.3", f"{float(v.get('o_ring_section_mm') or 0):g}")


def _rings(d2: float) -> list[dict]:
    return sorted((r for r in library.rows("GB/T 3452.1") if r["d2"] == d2 and r.get("status") != "unverified"), key=lambda r: r["d1"])


def gland(family: str, v: Values) -> dict:
    """Groove and O-ring for a piston or rod gland; raises when the section is not in the standard."""
    g = groove_row(v)
    if g is None:
        raise ValueError(f"GB/T 3452.3 has no O-ring section {v.get('o_ring_section_mm')}")
    service = v.get("service") or "hydraulic"
    side = "piston" if family == "o_ring_piston" else "rod"
    t = g[f"t_{side}_{service}"]
    b = g["b_pneumatic"] if service == "pneumatic" else g["b"]
    d2 = g["d2"]
    if side == "piston":
        d3 = float(v["bore_diameter_mm"]) - 2 * t
        ring = next((r for r in reversed(_rings(d2)) if r["d1"] * (1 + MIN_STRETCH) <= d3), None)
        groove_d = d3
    else:
        d5 = float(v["rod_diameter_mm"])
        ring = next((r for r in _rings(d2) if r["d1"] >= d5), None)
        groove_d = d5 + 2 * t
    return {"t": t, "b": b, "d2": d2, "groove_d": groove_d, "ring": ring, "Z": g["Z_min"]}


def _bore_conflicts(family: str):
    def conflicts(v: Values) -> list[tuple[str, str, list]]:
        if not v.get("o_ring_section_mm"):
            return []
        if groove_row(v) is None:
            return [("o_ring_section_mm", f"O 形圈截面 {v['o_ring_section_mm']} mm 不在 GB/T 3452.1 系列中",
                     [(f"{s} mm", s, i == 2) for i, s in enumerate(SECTIONS)])]
        key = "bore_diameter_mm" if family == "o_ring_piston" else "rod_diameter_mm"
        if not v.get(key):
            return []
        x = gland(family, v)
        if x["ring"] is None:
            return [("o_ring_section_mm", f"GB/T 3452.1 中没有截面 {x['d2']:g} mm 且能配这个沟槽的 O 形圈", [])]
        if family == "o_ring_piston" and x["groove_d"] < 0.5 * float(v["bore_diameter_mm"]):
            return [("o_ring_section_mm", "截面相对缸径过大，沟槽底径不到缸径的一半", [])]
        if family == "o_ring_rod_gland" and v.get("outer_diameter_mm") and float(v["outer_diameter_mm"]) <= x["groove_d"] + 2 * x["t"]:
            return [("outer_diameter_mm", f"外径至少要比沟槽底径 {x['groove_d']:g} mm 大两倍槽深", [])]
        return []
    return conflicts


def _looked_up(family: str):
    def looked_up(v: Values) -> list[tuple]:
        key = "bore_diameter_mm" if family == "o_ring_piston" else "rod_diameter_mm"
        if groove_row(v) is None or not v.get(key):
            return []
        x = gland(family, v)
        rule = f"GB/T 3452.3 d2 {x['d2']:g}, {v.get('service') or 'hydraulic'}"
        name = "d3" if family == "o_ring_piston" else "d6"
        out = [("groove_depth_mm", "沟槽深度 t", x["t"], "mm", rule), ("groove_width_mm", "沟槽宽度 b", x["b"], "mm", rule),
               ("groove_diameter_mm", f"沟槽底径 {name}", round(x["groove_d"], 3), "mm", f"{rule}: {name} = {'d4 - 2t' if name == 'd3' else 'd5 + 2t'}")]
        if x["ring"]:
            out.append(("o_ring", "配套 O 形圈", x["ring"]["designation"], None, "GB/T 3452.1, selection rule in seals.py"))
        return out
    return looked_up


def _length(v: Values) -> float:
    return float(v["length_mm"])


def frames(family: str):
    def f(v: Values):
        L = _length(v)
        return {
            # The groove sits mid-length: mate an O-ring's axis coaxial to "groove".
            "groove": ("axis", [Frame((0, 0, L / 2), UP, PX)]),
            "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, L), UP, PX)]),
        }
    return f


def piston_gen(v: Values):
    from build123d import Align, Cylinder, Pos

    x = gland("o_ring_piston", v)
    L, D = _length(v), float(v["bore_diameter_mm"])
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(D / 2, L, align=mn)
    body -= Pos(0, 0, (L - x["b"]) / 2) * (Cylinder(D / 2 + 1, x["b"], align=mn) - Cylinder(x["groove_d"] / 2, x["b"], align=mn))
    if v.get("rod_bore_mm"):
        body -= Cylinder(float(v["rod_bore_mm"]) / 2, L, align=mn)
    return body


def rod_gland_gen(v: Values):
    from build123d import Align, Cylinder, Pos

    x = gland("o_ring_rod_gland", v)
    L, d5 = _length(v), float(v["rod_diameter_mm"])
    D = float(v.get("outer_diameter_mm") or 0) or x["groove_d"] + 4 * x["t"] + 10
    mn = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Cylinder(D / 2, L, align=mn) - Cylinder(d5 / 2, L, align=mn)
    return body - Pos(0, 0, (L - x["b"]) / 2) * Cylinder(x["groove_d"] / 2, x["b"], align=mn)


def piston_bbox(v: Values):
    D = float(v["bore_diameter_mm"])
    return D, D, _length(v)


def rod_gland_bbox(v: Values):
    x = gland("o_ring_rod_gland", v)
    D = float(v.get("outer_diameter_mm") or 0) or x["groove_d"] + 4 * x["t"] + 10
    return D, D, _length(v)


def section_options(v: Values) -> list[tuple[str, str, bool]]:
    return [(f"{s} mm", s, s == "3.55") for s in SECTIONS]


def specs(P, M) -> dict[str, Any]:
    common = [P("o_ring_section_mm", "O 形圈截面 d2", required=True, options=section_options),
              P("service", "工况", None, "str", default="hydraulic", choices=SERVICES), P("length_mm", "长度", required=True)]
    note = ("groove (axis at mid-length: mate a GB/T 3452.1 O-ring coaxial here), axis, top, bottom; groove width and depth "
            "from GB/T 3452.3, the matching O-ring is reported as the o_ring param")
    return {
        "o_ring_piston": M("Piston with an O-ring groove (GB/T 3452.3)",
                           [P("bore_diameter_mm", "缸径 d4", required=True), *common, P("rod_bore_mm", "活塞杆孔径")],
                           frames("o_ring_piston"), piston_gen, piston_bbox, note,
                           conflicts=_bore_conflicts("o_ring_piston"), looked_up=_looked_up("o_ring_piston")),
        "o_ring_rod_gland": M("Rod gland with an internal O-ring groove (GB/T 3452.3)",
                              [P("rod_diameter_mm", "活塞杆直径 d5", required=True), *common, P("outer_diameter_mm", "外径")],
                              frames("o_ring_rod_gland"), rod_gland_gen, rod_gland_bbox, note,
                              conflicts=_bore_conflicts("o_ring_rod_gland"), looked_up=_looked_up("o_ring_rod_gland")),
    }
