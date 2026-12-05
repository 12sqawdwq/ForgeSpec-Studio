"""JB/T 7175.3 mounting geometry. Rail runs along Y, mounting normal is Z.

Simplified: rectangular rail and U-section carriage, no balls, returns, raceways or seals.
Rail height, carriage length and bottom clearance are user inputs absent from table 8-3-11.
The carriage channel has 0.1 mm clearance per side (engineering assumption).
"""

import math

from . import library
from .mechanisms import DOWN, PX, UP, Frame

STANDARD = "JB/T 7175.3"
SIDE_CLEARANCE = 0.1


def row(v):
    return library.get(STANDARD, str(v.get("designation", "")))


def conflicts(v):
    r = row(v)
    if not v.get("designation"):
        return []
    if r is None:
        return [("designation", "规格不在 JB/T 7175.3 表8-3-11中", [(x["designation"], x["designation"], i == 0) for i, x in enumerate(library.rows(STANDARD))])]
    out = []
    height = v.get("rail_height_mm")
    if height is not None and not 0 < float(height) < r["H"] - SIDE_CLEARANCE:
        out.append(("rail_height_mm", "导轨高度须低于标准装配高度", []))
    length = v.get("carriage_length_mm")
    if length is not None and float(length) <= r["L"] + float(r["M"][1:]):
        out.append(("carriage_length_mm", "滑块全长须容纳纵向孔距及两端孔半径", []))
    clearance = v.get("bottom_clearance_mm")
    if clearance is not None and height is not None and not 0 < float(clearance) < float(height):
        out.append(("bottom_clearance_mm", "滑块底部间隙须大于零且低于导轨高度", []))
    if v.get("length_mm") is not None and float(v["length_mm"]) < r["d"] * 2:
        out.append(("length_mm", "导轨长度不足以容纳安装孔", []))
    for name, _, value, _, _ in looked_up(v):
        if v.get(name) is not None and v[name] != value:
            out.append((name, f"标准值为 {value}", [(str(value), str(value), True)]))
    return out


def looked_up(v):
    r = row(v)
    if r is None:
        return []
    return [(name, label, r[col], "mm", f"{STANDARD}, table 8-3-11, size {r['designation']}") for name, label, col in (
        ("rail_width_mm", "导轨宽B", "B"), ("hole_pitch_mm", "导轨孔距F", "F"), ("assembled_height_mm", "装配高H", "H"),
        ("transverse_hole_span_mm", "滑块横向孔距C", "C"), ("longitudinal_hole_span_mm", "滑块纵向孔距L", "L"))]


def rail_holes(v):
    from .engine import HoleSet
    from . import standards as S

    r, length, height = row(v), float(v["length_mm"]), float(v["rail_height_mm"])
    # Engineering assumption: centre the standard-pitch pattern with at least one hole diameter at each end.
    count = max(1, math.floor((length - 2 * r["d"]) / r["F"]) + 1)
    start = -(count - 1) * r["F"] / 2
    pts = [((0, start + i * r["F"], height), DOWN) for i in range(count)]
    sizes = [s for s in S.available_sizes("ISO 4762") if "x" not in s and S.clearance_hole(s) <= r["d"]]
    bolt = max(sizes, key=lambda s: S.thread(s)["d"])
    return {"bolt_holes": HoleSet(pts, height, bolt, "clearance", r["d"])}


def rail_frames(v):
    from .engine import hole_frames_of

    return {"slide": ("axis", [Frame((0, 0, 0), (0, 1, 0), PX)]),
            "transverse": ("axis", [Frame((0, 0, 0), PX, UP)]),
            "mount": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            **hole_frames_of(rail_holes(v))}


def rail_generate(v):
    from build123d import Align, Box, Cylinder, Pos

    r, height = row(v), float(v["rail_height_mm"])
    shape = Box(r["B"], float(v["length_mm"]), height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    for (x, y, _), _ in rail_holes(v)["bolt_holes"].pts:
        shape -= Pos(x, y, 0) * Cylinder(r["d"] / 2, height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return shape


def carriage_holes(v):
    from .engine import HoleSet

    r = row(v)
    pts = [((x * r["C"] / 2, y * r["L"] / 2, r["H"]), DOWN) for x in (-1, 1) for y in (-1, 1)]
    return {"bolt_holes": HoleSet(pts, r["H"] - float(v["bottom_clearance_mm"]), r["M"], "tapped")}


def carriage_frames(v):
    from .engine import hole_frames_of

    return {"slide": ("axis", [Frame((0, 0, 0), (0, 1, 0), PX)]),
            "mount": ("plane", [Frame((0, 0, row(v)["H"]), UP, PX)]),
            **hole_frames_of(carriage_holes(v))}


def carriage_generate(v):
    from build123d import Align, Box, Pos
    from .engine import drill

    r, length = row(v), float(v["carriage_length_mm"])
    bottom, height = float(v["bottom_clearance_mm"]), float(v["rail_height_mm"])
    align = (Align.CENTER, Align.CENTER, Align.MIN)
    shape = Pos(0, 0, bottom) * Box(r["B"] + 2 * r["W"], length, r["H"] - bottom, align=align)
    shape -= Box(r["B"] + 2 * SIDE_CLEARANCE, length, height + SIDE_CLEARANCE, align=align)
    return drill(shape, carriage_holes(v)["bolt_holes"])


def specs(P, M):
    return {
        "linear_rail": M("JB/T 7175.3 four-raceway linear rail mounting geometry", [
            P("designation", "规格", None, "str", required=True), P("length_mm", "导轨长度", required=True),
            P("rail_height_mm", "导轨高度（用户尺寸）", required=True), P("rail_width_mm", "要求的导轨宽"), P("hole_pitch_mm", "要求的孔距")],
            rail_frames, rail_generate, lambda v: (row(v)["B"], float(v["length_mm"]), float(v["rail_height_mm"])),
            "slide (along +Y at rail centre; prismatic mate to carriage slide, offset is travel); transverse (across the rail, +X); mount (bottom); bolt_holes. Rectangular rail, centred pitch pattern, plain holes without counterbores.",
            holes=rail_holes, hole_names=("bolt_holes",), conflicts=conflicts, looked_up=looked_up),
        "linear_carriage": M("JB/T 7175.3 threaded four-hole carriage mounting geometry", [
            P("designation", "规格", None, "str", required=True), P("carriage_length_mm", "滑块全长（用户尺寸）", required=True),
            P("rail_height_mm", "导轨高度（用户尺寸）", required=True), P("bottom_clearance_mm", "滑块底部间隙（用户尺寸）", required=True)],
            carriage_frames, carriage_generate, lambda v: (row(v)["B"] + 2 * row(v)["W"], float(v["carriage_length_mm"]), row(v)["H"] - float(v["bottom_clearance_mm"])),
            "slide (prismatic to rail slide); mount (top at assembled height H); bolt_holes (four tapped M holes at C x L). Simplified U section, 0.1 mm channel side/top clearance, no balls or returns.",
            holes=carriage_holes, hole_names=("bolt_holes",), conflicts=conflicts, looked_up=looked_up),
    }
