"""Hub keyways for parallel keys (GB/T 1095): the slot width b and hub depth t2 come from the
library row for the bore diameter. Shared by every family with a shaft bore (couplings, pulleys,
sprockets); the slot runs the full bore length on the +X side of a bore along Z."""

from __future__ import annotations

from typing import Any

from . import library

STANDARD = "GB/T 1095"
CHOICES = (STANDARD, "none")


def row(bore: float) -> dict | None:
    """The key size for a shaft diameter: shaft_over < d <= shaft_to."""
    return next((r for r in library.rows(STANDARD) if r.get("status") != "unverified"
                 and r["shaft_over_mm"] < bore <= r["shaft_to_mm"]), None)


def wanted(v: dict[str, Any]) -> bool:
    return v.get("keyway", STANDARD) != "none" and bool(v.get("bore_diameter_mm"))


def depth(bore: float) -> float | None:
    """Radius of the slot floor: d / 2 + t2, or None when the table has no row for the bore."""
    r = row(bore)
    return bore / 2 + r["t2"] if r else None


def cut(body, bore: float, z0: float, length: float):
    """Body minus the hub slot of a bore on the Z axis from z0 over length."""
    from build123d import Align, Box, Pos

    r = row(bore)
    if r is None:
        return body
    return body - Pos(0, 0, z0) * Box(bore / 2 + r["t2"], r["b"], length, align=(Align.MIN, Align.CENTER, Align.MIN))


def param(P):
    return P("keyway", "轴孔键槽", None, "str", default=STANDARD, choices=CHOICES)


def looked_up(v: dict[str, Any], bore: float | None = None, label: str = "") -> list[tuple]:
    d = float(bore or v.get("bore_diameter_mm") or 0)
    r = row(d) if v.get("keyway", STANDARD) != "none" and d else None
    if r is None:
        return []
    rule = f"{STANDARD} {r['designation']} for d {r['shaft_over_mm']:g}–{r['shaft_to_mm']:g} mm"
    suffix = f"_{label}" if label else ""
    return [(f"keyway_width{suffix}_mm", f"键槽宽 b{label}", r["b"], "mm", rule + " (hub JS9 normal fit)"),
            (f"keyway_depth{suffix}_mm", f"轮毂槽深 t2{label}", r["t2"], "mm", rule)]


def conflicts(v: dict[str, Any], wall_radius: float, bore: float | None = None) -> list[tuple]:
    """A slot floor at or beyond the hub's outer radius would cut through it."""
    d = float(bore or v.get("bore_diameter_mm") or 0)
    if v.get("keyway", STANDARD) == "none" or not d:
        return []
    floor = depth(d)
    if floor is None:
        return [("keyway", f"{STANDARD} 没有 {d:g} mm 轴径的键槽尺寸", [("不开键槽", "none", True)])]
    if floor > wall_radius - 1:
        return [("keyway", f"{STANDARD} 键槽槽底半径 {floor:g} mm 会切穿轮毂（轮毂可用半径 {wall_radius:g} mm）",
                 [("不开键槽", "none", True)])]
    return []
