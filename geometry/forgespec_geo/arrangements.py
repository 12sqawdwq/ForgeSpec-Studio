"""Bearing arrangements: a matched pair of GB/T 297 tapered roller or GB/T 292 angular contact ball
bearings, back-to-back (O), face-to-face (X) or in tandem, with an optional pair of spacer rings and an
optional GB/T 812 round nut locked by a GB/T 858 tab washer at the shaft end.

Layout: the shaft axis is Z; the first bearing's end face sits on the shaft shoulder at z = 0 and the
pair, spacers, tab washer and nut follow along +Z. Every dimension comes from the tables: d, D, the
width (T or B), the load centre distance a, the shoulder diameters da_min / Da_max, and the nut and
washer for the shaft end thread.

Load centres: a is measured from the outer ring's back face (the thick face of a tapered roller
bearing's cup or of an angular contact bearing's outer ring) toward its front. Back-to-back puts the
back faces together, so the load centres move apart (span s + 2a); face-to-face puts the fronts
together (span 2W + s - 2a); tandem keeps both one way (span W + s).

Simplified, labelled: spacer rings run from d to da_min (inner) and from Da_max to D (outer); the
tab washer is a plain ring from d to D1 with thickness S (tabs not modelled); the nut is a ring from
its thread diameter to dk with 4 or 6 slots h x t.
"""

from __future__ import annotations

from typing import Any

from . import library
from .mechanisms import DOWN, PX, UP, Frame

Values = dict[str, Any]
BEARINGS = {"GB/T 297": "tapered roller", "GB/T 292": "angular contact ball"}
ARRANGEMENTS = ("back_to_back", "face_to_face", "tandem")
NUT, WASHER = "GB/T 812", "GB/T 858"


def _ok(standard: str) -> list[dict]:
    return [r for r in library.rows(standard) if r.get("status") != "unverified"]


def bearing_row(v: Values) -> tuple[str, dict] | None:
    code = str(v.get("bearing") or "").upper().replace(" ", "")
    for std in BEARINGS:
        for r in _ok(std):
            if r["designation"].upper() == code:
                return std, r
    return None


def _width(std: str, r: dict) -> float:
    return r["T"] if std == "GB/T 297" else r["B"]


def nut_row(d: float) -> dict | None:
    """The GB/T 812 nut for a bearing of bore d: thread d when the table has it, else the largest below."""
    rows = [r for r in _ok(NUT) if r["d"] <= d]
    return max(rows, key=lambda r: r["d"]) if rows else None


def washer_row(nut: dict) -> dict | None:
    return next((r for r in _ok(WASHER) if r["thread_d"] == nut["d"]), None)


def _spacer(v: Values) -> float:
    return float(v.get("spacer_mm") or 0)


def _locked(v: Values) -> bool:
    return str(v.get("lock_nut") or "no").lower() in ("yes", "true", "1")


def layout(v: Values) -> dict:
    """Axial positions and the table values the arrangement uses."""
    found = bearing_row(v)
    if found is None:
        raise ValueError(f"no GB/T 297 or GB/T 292 bearing {v.get('bearing')}")
    std, r = found
    w, s, a = _width(std, r), _spacer(v), r["a"]
    arr = str(v.get("arrangement") or "back_to_back")
    # back faces (from which a runs toward the front) of the two bearings and the side each a runs to
    backs = {"back_to_back": ((w, -1), (w + s, 1)), "face_to_face": ((0.0, 1), (2 * w + s, -1)), "tandem": ((0.0, 1), (w + s, 1))}[arr]
    centres = [z + sign * a for z, sign in backs]
    out = {"std": std, "row": r, "width": w, "spacer": s, "arrangement": arr, "centres": centres, "span": abs(centres[1] - centres[0]),
           "flip": [sign < 0 for _, sign in backs], "pair_end": 2 * w + s, "end": 2 * w + s}
    if _locked(v):
        nut = nut_row(r["d"])
        washer = washer_row(nut) if nut else None
        if nut is None or washer is None:
            raise ValueError(f"no GB/T 812 nut and GB/T 858 washer for a {r['d']:g} mm bore")
        out |= {"nut": nut, "washer": washer, "end": out["pair_end"] + washer["S"] + nut["m"]}
    return out


def _options(v: Values) -> list[tuple[str, str, bool]]:
    code = str(v.get("bearing") or "30208").upper()
    std = "GB/T 292" if code.startswith("7") else "GB/T 297"
    want = float(v.get("bore_diameter_mm") or 40)
    rows = sorted(_ok(std), key=lambda r: (abs(r["d"] - want), r["designation"]))[:3]
    return [(f"{r['designation']} (d {r['d']:g}, D {r['D']:g})", r["designation"], i == 0) for i, r in enumerate(rows)]


def _conflicts(v: Values) -> list[tuple[str, str, list]]:
    if not v.get("bearing"):
        return []
    found = bearing_row(v)
    if found is None:
        return [("bearing", f"GB/T 297 / GB/T 292 没有轴承 {v['bearing']}，需取标准代号", _options(v))]
    _, r = found
    if v.get("bore_diameter_mm") and abs(float(v["bore_diameter_mm"]) - r["d"]) > 1e-6:
        return [("bearing", f"{r['designation']} 内径 {r['d']:g} mm 与轴径 {float(v['bore_diameter_mm']):g} mm 不符", _options(v))]
    return []


def frames(v: Values):
    lay = layout(v)
    z_cap = lay["pair_end"]
    return {"axis": ("axis", [Frame((0, 0, 0), UP, PX)]), "bore": ("hole", [Frame((0, 0, 0), UP, PX)]),
            "shoulder": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "seat": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "cap": ("plane", [Frame((0, 0, z_cap), UP, PX)]), "end": ("plane", [Frame((0, 0, lay["end"]), UP, PX)]),
            "load_centres": ("axis", [Frame((0, 0, z), UP, PX) for z in lay["centres"]]),
            "outer_diameter": ("hole", [Frame((0, 0, 0), UP, PX)])}


def gen(v: Values):
    from build123d import Align, Box, Compound, Cylinder, Pos, Rot

    from .bearings import bearing_shape

    lay = layout(v)
    r, w, s = lay["row"], lay["width"], lay["spacer"]
    d, D = r["d"], r["D"]
    mn = (Align.CENTER, Align.CENTER, Align.MIN)

    def ring(ro, ri, h, z):
        return Pos(0, 0, z) * (Cylinder(ro / 2, h, align=mn) - Cylinder(ri / 2, h, align=mn))

    one = bearing_shape(lay["std"], {"inner_diameter_mm": d, "outer_diameter_mm": D, "width_mm": w})
    components = []
    for z0, flip in zip((0.0, w + s), lay["flip"]):
        # the generator puts the outer ring's back face (cup back face) at z = w; flipped, at z = 0
        b = Pos(0, 0, z0 + w) * Rot(180, 0, 0) * one if flip else Pos(0, 0, z0) * one
        components.append(b)
    if s > 0:
        components.extend((ring(r["da_min"], d, s, w), ring(D, r["Da_max"], s, w)))
    if "nut" in lay:
        nut, washer, z = lay["nut"], lay["washer"], lay["pair_end"]
        components.append(ring(washer["D1"], washer["d"], washer["S"], z))
        z += washer["S"]
        n = ring(nut["dk"], nut["d"], nut["m"], z)
        for k in range(nut["slots"]):
            n -= Rot(0, 0, 360 * k / nut["slots"]) * Pos(nut["dk"] / 2, 0, z) * Box(2 * nut["t_min"], nut["h_min"], 2 * nut["m"], align=(Align.CENTER, Align.CENTER, Align.CENTER))
        components.append(n)
    # Keep contacting hardware separate; fusing flipped bearing faces can create invalid BReps.
    return Compound(children=components)


def bbox(v: Values):
    lay = layout(v)
    D = max(lay["row"]["D"], lay["nut"]["dk"] if "nut" in lay else 0)
    return D, D, lay["end"]


def problems(v: Values, shaft_diameter: float | None = None, housing_bore: float | None = None) -> list[str]:
    """Self-checks of the arrangement against the tables: the shaft and housing seat fit the bearing,
    the nut thread does not exceed the bore, the nut face reaches the inner ring and the load centres
    of a back-to-back pair lie farther apart than those of a face-to-face pair."""
    lay = layout(v)
    r, out = lay["row"], []
    if shaft_diameter is not None and abs(shaft_diameter - r["d"]) > 1e-6:
        out.append(f"shaft Ø{shaft_diameter:g} != bearing bore d {r['d']:g}")
    if housing_bore is not None and abs(housing_bore - r["D"]) > 1e-6:
        out.append(f"housing bore Ø{housing_bore:g} != bearing D {r['D']:g}")
    if not r["d"] < r["da_min"] < r["Da_max"] < r["D"]:
        out.append(f"shoulders d {r['d']:g} < da {r['da_min']:g} < Da {r['Da_max']:g} < D {r['D']:g} do not hold")
    if "nut" in lay:
        nut = lay["nut"]
        if nut["d"] > r["d"]:
            out.append(f"nut thread {nut['designation']} larger than the bore")
        if nut["d1"] <= r["d"]:
            out.append(f"nut face d1 {nut['d1']:g} does not reach the inner ring")
    other = {"back_to_back": "face_to_face", "face_to_face": "back_to_back"}.get(lay["arrangement"])
    if other:
        span2 = layout({**v, "arrangement": other})["span"]
        wide, narrow = (lay["span"], span2) if lay["arrangement"] == "back_to_back" else (span2, lay["span"])
        if wide <= narrow:
            out.append(f"back-to-back span {wide:g} not wider than face-to-face {narrow:g}")
    return out


def looked_up(v: Values) -> list[tuple]:
    found = bearing_row(v)
    if found is None:
        return []
    lay = layout(v)
    std, r = found
    rule = f"{std} {r['designation']}"
    label = {"back_to_back": "背对背 (O)", "face_to_face": "面对面 (X)", "tandem": "串联"}[lay["arrangement"]]
    out = [("bearing_type", "轴承类型", BEARINGS[std], None, rule), ("inner_diameter_mm", "内径 d", r["d"], "mm", rule),
           ("outer_diameter_mm", "外径 D", r["D"], "mm", rule), ("width_mm", "宽度 T" if std == "GB/T 297" else "宽度 B", lay["width"], "mm", rule),
           ("load_centre_mm", "载荷中心距 a", r["a"], "mm", rule),
           ("load_centre_span_mm", f"{label}载荷中心跨距", round(lay["span"], 3), "mm",
            f"{rule}: a from the outer ring back face; {lay['arrangement']} span = " + {"back_to_back": "s + 2a", "face_to_face": "2W + s - 2a", "tandem": "W + s"}[lay["arrangement"]]),
           ("shaft_shoulder_mm", "轴肩直径 da(min)", r["da_min"], "mm", rule), ("housing_shoulder_mm", "座孔挡肩直径 Da(max)", r["Da_max"], "mm", rule),
           ("length_mm", "总长", round(lay["end"], 3), "mm", "pair + spacers + tab washer + nut")]
    if "nut" in lay:
        nut, washer = lay["nut"], lay["washer"]
        out += [("lock_nut_size", "圆螺母", f"GB/T 812 {nut['designation']}", None, f"{NUT}: thread {'= bore' if nut['d'] == r['d'] else 'largest below the bore'}"),
                ("nut_outer_diameter_mm", "圆螺母外径 dk", nut["dk"], "mm", f"{NUT} {nut['designation']}"),
                ("nut_thickness_mm", "圆螺母厚 m", nut["m"], "mm", f"{NUT} {nut['designation']}"),
                ("tab_washer", "止动垫圈", f"GB/T 858 {washer['designation']}", None, WASHER),
                ("shaft_thread", "轴端螺纹", nut["designation"], None, f"{NUT} {nut['designation']}"),
                ("shaft_slot_mm", "轴端止动槽 b1×t", f"{washer['b1']:g}x{washer['t']:g}" if washer["t"] else f"{washer['b1']:g} (bearing locking size, no t printed)", None, f"{WASHER} {washer['designation']}")]
    return out


def specs(P, M) -> dict[str, Any]:
    return {
        "bearing_pair": M("Paired tapered roller / angular contact bearings (GB/T 297, GB/T 292) with spacers and GB/T 812 lock nut", [
            P("bearing", "轴承代号", None, "str", required=True, options=_options),
            P("arrangement", "配置", None, "str", default="back_to_back", choices=ARRANGEMENTS),
            P("spacer_mm", "隔圈长度", "mm", default=0), P("lock_nut", "锁紧螺母", None, "str", default="no", choices=("no", "yes")),
            P("bore_diameter_mm", "轴径")],
            frames, gen, bbox,
            "axis / bore / seat (shaft axis along Z from the shoulder face: mate a shaft or housing bore coaxial), shoulder (z = 0, on the shaft "
            "shoulder of diameter da), cap (outer ring end: an end cap seats here to set the clearance), end (after the nut), load_centres; the "
            "bearing data, load centre span, shoulder diameters, nut and tab washer come from GB/T 297/292, 812 and 858",
            conflicts=_conflicts, looked_up=looked_up),
    }
