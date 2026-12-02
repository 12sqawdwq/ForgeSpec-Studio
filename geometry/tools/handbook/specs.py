"""Per-table extraction specs for the L1 library. Each spec names its handbook pages and turns the
stacked column values into rows, with checks that mark a table unverified when they fail."""

from __future__ import annotations

import math
import re
from pathlib import Path

from extract import columns, expand, fill_down, grid, num, tol_units
from hoisting_tables import specs as hoisting_specs


def bearing_bore(designation: str) -> float | None:
    """Bore from a rolling bearing designation (GB/T 272): '/22' -> 22, code 00..03 -> 10/12/15/17,
    code 04..99 -> 5 x code, a one-digit code below 10 mm -> that digit."""
    m = re.fullmatch(r"\d+?/(\d+(?:\.\d+)?)", designation)
    if m:
        return float(m.group(1))
    if not designation.isdigit():
        return None
    if len(designation) >= 4:
        code = int(designation[-2:])
        return {0: 10.0, 1: 12.0, 2: 15.0, 3: 17.0}.get(code, 5.0 * code)
    return float(designation[-1])


def bearing_table(names: list[str], width: str = "B"):
    """Extractor for a rolling bearing table printed like GB/T 276: per page, each data row stacks
    one value per bearing in every column except d, which lists each bore once. The bore comes from
    the designation (suffixes such as C, AC, B dropped) and must be one of the page's d values."""
    code_at = names.index("designation")

    def extract(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
        rows: list[dict] = []
        issues: list[str] = []
        for page in spec["pages"]:
            for cols in grid(pdf_dir, spec["vol"], page):
                if len(cols) != len(names) or not cols[0] or num(cols[0][0]) is None or not cols[code_at]:
                    continue  # header row (its d cell reads "d") or a row of another table
                n = len(cols[code_at])
                page_bores = {num(v) for v in cols[0]}
                for i in range(n):
                    r: dict = {}
                    for j, name in enumerate(names):
                        if j == 0:
                            continue
                        v = cols[j][i] if len(cols[j]) == n else None
                        r[name] = v if name == "designation" else (num(v) if v is not None else None)
                    r["d"] = bearing_bore(re.sub(r"[A-Z]+$", "", r["designation"]))
                    problems = []
                    if r["d"] is None or r["d"] not in page_bores:
                        problems.append(f"bore {r['d']} not in the page's d column")
                    if not (r["d"] and r["D"] and r[width] and r["d"] < r["D"] and r[width] < r["D"]):
                        problems.append(f"d < D and {width} < D do not hold")
                    # radial bearings only: a thrust bearing's shaft washer sits outside its housing washer
                    if width == "B" and r.get("da_min") and r.get("Da_max") and not (r["d"] <= r["da_min"] < r["Da_max"] <= r["D"]):
                        problems.append("mounting diameters outside d..D")
                    if problems:
                        r["status"] = "unverified"
                        issues.append(f"p{page} {r['designation']}: " + "; ".join(problems))
                    rows.append({k: r[k] for k in ["designation", *[x for x in names if x != "designation"]]}
                                | ({"status": r["status"]} if "status" in r else {}))
        seen: set[str] = set()
        for r in rows:
            if r["designation"] in seen:
                issues.append(f"duplicate designation {r['designation']}")
            seen.add(r["designation"])
        return rows, issues

    return extract


deep_groove_ball = bearing_table(["d", "D", "B", "Cr_kN", "C0r_kN", "n_grease_rpm", "n_oil_rpm", "mass_kg", "designation",
                                  "d2", "D2", "r_min", "da_min", "Da_max", "ra_max", "Dw", "Z"])


def _range(text: str) -> tuple[float | None, float | None]:
    """'>8~10' -> (8, 10); '6~8' -> (6, 8); '—' -> (None, None)."""
    m = re.fullmatch(r">?\s*(\d+(?:\.\d+)?)\s*~\s*(\d+(?:\.\d+)?)", text.replace(" ", ""))
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def _tol(t) -> dict | None:
    return {"upper": t[0], "lower": t[1]} if t else None


def it_grades(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    grades = [f"IT{i}" for i in range(1, 19)]
    for r in grid(pdf_dir, spec["vol"], spec["pages"][0])[3:]:
        vals = [c[0] if c else "" for c in r]
        over, to = num(vals[0]), num(vals[1])
        row = {"over_mm": over or 0.0, "to_mm": to}
        for g, v in zip(grades, vals[2:]):
            x = num(v)
            # IT1..IT11 are printed in micrometres, IT12..IT18 in millimetres; store micrometres.
            row[g + "_um"] = None if x is None else round(x * (1000 if int(g[2:]) >= 12 else 1), 3)
        rows.append(row)
    for prev, r in zip([None, *rows], rows):
        seq = [r[g + "_um"] for g in grades if r[g + "_um"] is not None]
        if seq != sorted(seq):
            issues.append(f"{r['over_mm']}-{r['to_mm']}: tolerances do not grow with the grade")
        if prev and prev["to_mm"] != r["over_mm"]:
            issues.append(f"size ranges not contiguous at {r['over_mm']}")
    return rows, issues


def _pitch_token(t: str) -> tuple[float | None, bool]:
    """'(1)' is a pitch to avoid where possible; return (pitch, preferred)."""
    m = re.fullmatch(r"\((\d+(?:\.\d+)?)\)", t)
    return (float(m.group(1)), False) if m else (num(t), True)


def metric_threads(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 196 basic dimensions; the first pitch listed for a diameter is the coarse pitch (GB/T 193).
    Checks d2 = d - 0.649519P and d1 = d - 1.082532P from the basic profile."""
    rows, issues = [], []
    for page in spec["pages"]:
        for r in grid(pdf_dir, spec["vol"], page)[2:]:
            for half in (r[:6], r[6:12]):
                ds = [(i + 1, num(c[0])) for i, c in enumerate(half[:3]) if c and num(c[0]) is not None]
                if len(ds) != 1 or not half[3]:
                    continue
                series, d = ds[0]
                pitches = [_pitch_token(t) for t in half[3]]
                d2s, d1s = [num(t) for t in half[4]], [num(t) for t in half[5]]
                if not (len(pitches) == len(d2s) == len(d1s)):
                    issues.append(f"p{page} d={d}: {len(pitches)} pitches, {len(d2s)} d2, {len(d1s)} d1")
                    continue
                for k, ((p, pref), d2, d1) in enumerate(zip(pitches, d2s, d1s)):
                    # GB/T 193 lists a coarse pitch, printed first, for series 1 and 2 diameters up to M64
                    # and for M9 and M11 of series 3; the other series 3 diameters are fine-pitch only.
                    coarse = k == 0 and d <= 64 and (series in (1, 2) or d in (9, 11)) and p == max(x[0] or 0 for x in pitches)
                    row = {"designation": f"M{d:g}" if coarse else f"M{d:g}x{p:g}", "d": d, "pitch": p, "coarse": coarse,
                           "series": series, "preferred_pitch": pref, "d2": d2, "d1": d1}
                    if p is None or d2 is None or d1 is None or abs(d - 0.649519 * p - d2) > 0.002 or abs(d - 1.082532 * p - d1) > 0.002:
                        row["status"] = "unverified"
                        issues.append(f"p{page} {row['designation']}: d2/d1 do not match the basic profile")
                    rows.append(row)
    return rows, issues


def keyways(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    tol = {3, 4, 5, 6, 7, 9, 11}
    raw = []
    for r in grid(pdf_dir, spec["vol"], spec["pages"][0])[5:]:
        out, bad = expand(r, 1, tol)
        if bad:
            issues.append(f"{r[1]}: columns {sorted(bad)} could not be aligned")
        raw += out
    fill_down(raw, tol | {12, 13})
    for x in raw:
        lo, hi = _range(x[0] or "")
        b, h = (num(v) for v in (x[1] or "x").split("×")) if x[1] and "×" in x[1] else (None, None)
        row = {"designation": f"{b:g}x{h:g}" if b and h else x[1], "shaft_over_mm": lo, "shaft_to_mm": hi, "b": b, "h": h,
               "b_N9_shaft": _tol(x[3]), "b_JS9_hub": _tol(x[4]), "b_P9": _tol(x[5]), "b_H9_shaft": _tol(x[6]), "b_D10_hub": _tol(x[7]),
               "t1": num(x[8] or ""), "t1_tol": _tol(x[9]), "t2": num(x[10] or ""), "t2_tol": _tol(x[11]),
               "r_min": num(x[12] or ""), "r_max": num(x[13] or "")}
        if not (b and h and row["t1"] and row["t2"] and row["t1"] < h and row["t2"] < h and num(x[2] or "") == b):
            row["status"] = "unverified"
            issues.append(f"{row['designation']}: b/h/t1/t2 inconsistent")
        rows.append(row)
    for prev, r in zip(rows, rows[1:]):
        if prev["shaft_to_mm"] != r["shaft_over_mm"]:
            issues.append(f"shaft ranges not contiguous at {r['designation']}")
    return rows, issues


def shaft_circlips(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    tol = {2, 4, 9, 11}
    raw = []
    for page in spec["pages"]:
        for r in grid(pdf_dir, spec["vol"], page):
            if not r or not r[0] or num(r[0][0]) is None or len(r) not in (14, 15):
                continue
            if len(r) == 14:
                r = [*r[:7], [], *r[7:]]  # pages after the first drop the h column (small sizes only)
            out, bad = expand(r, 0, tol)
            for x in out:
                x.append(bad)
            raw += out
    fill_down(raw, tol | {3, 5, 6, 10, 12})
    for x in raw:
        d0 = num(x[0])
        if rows and d0 <= rows[-1]["d0"]:
            break  # the next table on the page (GB/T 895) restarts the sizes
        row = {"designation": f"{d0:g}", "d0": d0, "d": num(x[1] or ""), "d_tol": _tol(x[2]), "s": num(x[3] or ""), "s_tol": _tol(x[4]),
               "b": num(x[5] or ""), "d1": num(x[6] or ""), "d2": num(x[8] or ""), "d2_tol": _tol(x[9]), "m": num(x[10] or ""),
               "m_tol": _tol(x[11]), "n_min": num(x[12] or ""), "d3_min": num(x[13] or "")}
        problems = [f"columns {sorted(x[15])} not aligned"] if x[15] else []
        if not (row["d"] and row["d2"] and row["d"] < row["d2"] < d0):
            problems.append("free bore < groove diameter < shaft does not hold")
        if not (row["s"] and row["m"] and row["m"] > row["s"]):
            problems.append("groove width must exceed ring thickness")
        if problems:
            row["status"] = "unverified"
            issues.append(f"d0={d0:g}: " + "; ".join(problems))
        rows.append(row)
    return rows, issues


def gear_modules(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    r = grid(pdf_dir, spec["vol"], spec["pages"][0])[2]
    rows = []
    for j, cell in enumerate(r):
        for t in cell:
            m, preferred = _pitch_token(t)
            if m is not None:
                rows.append({"designation": f"m{m:g}", "module": m, "series": "I" if j % 2 == 0 else "II", "avoid": not preferred})
    rows.sort(key=lambda x: x["module"])
    issues = [] if len({x["module"] for x in rows}) == len(rows) else ["duplicate modules"]
    return rows, issues


SPECS = [
    {
        "id": "GB/T 276",
        "description_zh": "深沟球轴承（60000 型）的外形尺寸 d/D/B、基本额定载荷、极限转速、安装尺寸（轴肩、座孔肩直径）和球数，按轴承代号查。用于选轴承、定轴径和座孔、画轴承。",
        "description_en": "Deep groove ball bearings (type 60000): boundary dimensions d/D/B, load ratings, limiting speeds, mounting (shoulder) diameters and ball data, keyed by bearing code. Used to pick bearings and size shafts, housings and the bearing model.",
        "year": None,  # the handbook cites GB/T 276 without a year
        "iso": "ISO 15",
        "title": "Rolling bearings - Deep groove ball bearings - Boundary dimensions",
        "title_zh": "滚动轴承 深沟球轴承 外形尺寸",
        "family": "ball_bearing",
        "key": "designation",
        "vol": 2,
        "pages": list(range(1112, 1119)),
        "table": "深沟球轴承（摘自 GB/T 276）",
        "columns": {
            "designation": "bearing code, 60000 type", "d": "bore, mm", "D": "outside diameter, mm", "B": "width, mm",
            "Cr_kN": "basic dynamic radial load rating, kN", "C0r_kN": "basic static radial load rating, kN",
            "n_grease_rpm": "limiting speed with grease, r/min", "n_oil_rpm": "limiting speed with oil, r/min", "mass_kg": "mass, kg",
            "d2": "inner ring shoulder diameter, mm", "D2": "outer ring shoulder diameter, mm", "r_min": "chamfer, mm",
            "da_min": "shaft shoulder diameter min, mm", "Da_max": "housing shoulder diameter max, mm", "ra_max": "fillet radius max, mm",
            "Dw": "ball diameter, mm", "Z": "number of balls",
        },
        "extract": deep_groove_ball,
    },
]

SPECS += [
    {
        "id": "GB/T 1800.1",
        "description_zh": "标准公差数值 IT1–IT18，按公称尺寸段给出（单位 μm）。用于把“Ø30 H7”这类公差代号换算成公差带宽度，是配合和公差判定的基础表。",
        "description_en": "Standard tolerance values IT1 to IT18 by nominal size range, in micrometres. Turns a tolerance code such as Ø30 H7 into a tolerance width; the base table for fit and tolerance checks.", "year": 2009, "iso": "ISO 286-1",
        "title": "Limits and fits - Standard tolerance grades IT1 to IT18", "title_zh": "极限与配合 标准公差数值",
        "family": None, "key": "to_mm", "vol": 1, "pages": [954], "table": "公称尺寸至3150mm的标准公差数值",
        "columns": {"over_mm": "nominal size over, mm", "to_mm": "nominal size up to and including, mm", "IT1_um..IT18_um": "standard tolerance, micrometres"},
        "extract": it_grades,
    },
    {
        "id": "GB/T 196",
        "description_zh": "普通螺纹（米制）基本尺寸：公称直径、螺距、中径 d2、小径 d1，含粗牙（M1–M64，按 GB/T 193）和全部细牙。用于螺栓、螺纹孔建模和旋合长度计算。",
        "description_en": "General purpose metric threads: nominal diameter, pitch, pitch diameter d2 and minor diameter d1, coarse pitches M1 to M64 (per GB/T 193) and all fine pitches. Used for screws, tapped holes and thread engagement.", "year": 2003, "iso": "ISO 724",
        "title": "General purpose metric screw threads - Basic dimensions", "title_zh": "普通螺纹 基本尺寸",
        "family": "metric_thread", "key": "designation", "vol": 2, "pages": [40, 41, 42, 43, 44], "table": "普通螺纹基本尺寸（摘自 GB/T 196—2003）",
        "columns": {"designation": "M<d> for coarse, M<d>x<P> for fine", "d": "nominal diameter, mm", "pitch": "pitch P, mm",
                    "coarse": "coarse pitch (GB/T 193)", "series": "diameter series 1, 2 or 3 (choose 1 first)",
                    "preferred_pitch": "false when the handbook brackets the pitch", "d2": "pitch diameter, mm", "d1": "minor diameter, mm"},
        "extract": metric_threads,
    },
    {
        "id": "GB/T 1095",
        "description_zh": "平键键槽尺寸与公差：按轴径段选键 b×h，给出轴槽深 t1、毂槽深 t2、正常/紧密/松连接三种配合的槽宽偏差和槽底圆角。用于轴毂键连接建模和校核。",
        "description_en": "Parallel key keyways: key size b x h by shaft diameter range, shaft depth t1, hub depth t2, keyway width deviations for normal, close and loose fits, and bottom radius. Used to model and check keyed shaft-hub joints.", "year": 2003, "iso": None,
        "title": "Parallel keys - Keyway dimensions and tolerances", "title_zh": "平键 键槽的剖面尺寸",
        "family": "parallel_key", "key": "designation", "vol": 2, "pages": [254], "table": "平键键槽的尺寸与公差（摘自 GB/T 1095—2003）",
        "columns": {"designation": "key b x h", "shaft_over_mm": "shaft diameter over, mm", "shaft_to_mm": "shaft diameter up to, mm",
                    "b": "key width, mm", "h": "key height, mm", "b_N9_shaft": "keyway width deviation, normal fit, shaft N9, mm",
                    "b_JS9_hub": "normal fit, hub JS9, mm", "b_P9": "close fit, shaft and hub P9, mm", "b_H9_shaft": "loose fit, shaft H9, mm",
                    "b_D10_hub": "loose fit, hub D10, mm", "t1": "shaft keyway depth, mm", "t2": "hub keyway depth, mm",
                    "r_min": "keyway bottom radius min, mm", "r_max": "keyway bottom radius max, mm"},
        "extract": keyways,
    },
    {
        "id": "GB/T 894.1",
        "description_zh": "轴用弹性挡圈 A 型：按轴径 d0 给出挡圈自由内径、厚度和沟槽尺寸（槽径 d2、槽宽 m、槽边距 n）。用于轴上零件（轴承、齿轮）的轴向固定。",
        "description_en": "Type A circlips for shafts: free inner diameter, thickness and groove dimensions (groove diameter d2, width m, edge distance n) by shaft diameter d0. Used to locate bearings and gears axially on shafts.", "year": 1986, "iso": None,
        "title": "Circlips for shafts, type A", "title_zh": "轴用弹性挡圈 A 型",
        "family": "circlip", "key": "designation", "vol": 2, "pages": [198, 199, 200, 201], "table": "轴用弹性挡圈（摘自 GB/T 894.1—1986）",
        "columns": {"designation": "shaft diameter d0", "d0": "shaft diameter, mm", "d": "free inner diameter, mm", "s": "thickness, mm",
                    "b": "lug width, mm", "d1": "plier hole diameter, mm", "d2": "groove diameter, mm", "m": "groove width, mm",
                    "n_min": "groove edge distance min, mm", "d3_min": "smallest bore the fitted ring passes, mm"},
        "extract": shaft_circlips,
    },
    {
        "id": "GB/T 1357",
        "description_zh": "圆柱齿轮模数系列：第 I 系列优先，第 II 系列其次，括号内的模数应避免。用于齿轮设计时把模数取到标准值并校核。",
        "description_en": "Cylindrical gear module series: series I first, series II second, bracketed modules to be avoided. Used to round a gear module to a standard value and to check it.", "year": 2008, "iso": "ISO 54",
        "title": "Cylindrical gears - Modules", "title_zh": "通用机械和重型机械用圆柱齿轮 模数",
        "family": "gear", "key": "designation", "vol": 3, "pages": [960], "table": "模数（摘自 GB/T 1357—2008）",
        "columns": {"module": "normal module m, mm", "series": "I preferred, II second choice", "avoid": "bracketed in the standard: avoid"},
        "extract": gear_modules,
    },
]

_BEARING_COLUMNS = {
    "designation": "bearing code", "d": "bore, mm", "D": "outside diameter, mm",
    "n_grease_rpm": "limiting speed with grease, r/min", "n_oil_rpm": "limiting speed with oil, r/min", "mass_kg": "mass, kg",
    "r_min": "chamfer, mm", "da_min": "shaft shoulder diameter min, mm", "Da_max": "housing shoulder diameter max, mm",
    "ra_max": "fillet radius max, mm",
}

SPECS += [
    {
        "id": "GB/T 292",
        "description_zh": "单列角接触球轴承（70000C/AC/B 型，接触角 15°/25°/40°）的外形尺寸 d/D/B、基本额定载荷、极限转速、载荷中心距 a、安装尺寸，按轴承代号查。用于主轴、轮毂单元等成对配置的轴承选型和建模。",
        "description_en": "Single-row angular contact ball bearings (types 70000C/AC/B, contact angles 15/25/40 deg): boundary dimensions d/D/B, load ratings, limiting speeds, load centre distance a and mounting diameters, keyed by bearing code. Used for paired bearing arrangements such as spindles and hub units.",
        "year": None, "iso": "ISO 15",
        "title": "Rolling bearings - Angular contact ball bearings - Boundary dimensions", "title_zh": "滚动轴承 角接触球轴承 外形尺寸",
        "family": "angular_contact_bearing", "key": "designation", "vol": 2, "pages": [1153, 1154, 1155, 1156, 1157],
        "table": "单列角接触球轴承（摘自 GB/T 292）",
        "columns": {**_BEARING_COLUMNS, "B": "width, mm", "Cr_kN": "basic dynamic radial load rating, kN",
                    "C0r_kN": "basic static radial load rating, kN", "d2": "inner ring shoulder diameter, mm",
                    "D2": "outer ring shoulder diameter, mm", "a": "load centre distance from the face, mm", "r1_min": "front chamfer, mm"},
        "extract": bearing_table(["d", "D", "B", "Cr_kN", "C0r_kN", "n_grease_rpm", "n_oil_rpm", "mass_kg", "designation",
                                  "d2", "D2", "a", "r_min", "r1_min", "da_min", "Da_max", "ra_max"]),
    },
    {
        "id": "GB/T 301",
        "description_zh": "单向推力球轴承（51000 型）的外形尺寸 d/D/T、基本额定轴向载荷、最小载荷常数、极限转速、座圈尺寸和安装尺寸，按轴承代号查。用于承受单向轴向载荷的支承建模。",
        "description_en": "Single-direction thrust ball bearings (type 51000): boundary dimensions d/D/T, axial load ratings, minimum load constant, limiting speeds, washer dimensions and mounting diameters, keyed by bearing code. Used for supports that take a one-way axial load.",
        "year": 1995, "iso": "ISO 104",
        "title": "Rolling bearings - Thrust ball bearings - Boundary dimensions", "title_zh": "滚动轴承 推力球轴承 外形尺寸",
        "family": "thrust_ball_bearing", "key": "designation", "vol": 2, "pages": [1247, 1248, 1249, 1250],
        "table": "单向推力球轴承（摘自 GB/T 301—1995）",
        "columns": {**_BEARING_COLUMNS, "T": "height, mm", "Ca_kN": "basic dynamic axial load rating, kN",
                    "C0a_kN": "basic static axial load rating, kN", "A": "minimum load constant",
                    "d1_min": "housing washer bore min, mm", "D1_max": "shaft washer outside diameter max, mm"},
        "extract": bearing_table(["d", "D", "T", "Ca_kN", "C0a_kN", "A", "n_grease_rpm", "n_oil_rpm", "mass_kg", "designation",
                                  "d1_min", "D1_max", "r_min", "da_min", "Da_max", "ra_max"], width="T"),
    },
]


def flange_couplings(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 5843 rigid flange couplings: each size prints its torque, speed and flange dimensions
    once, then one line per shaft bore; the bore lengths L (Y, J1) print on the first bore of each
    length group (GB/T 3852) and hold for the bores below it within the same size."""
    rows: list[dict] = []
    issues: list[str] = []
    raw: list[list] = []
    for page, table in ((453, 1), (454, 0)):
        for r in grid(pdf_dir, spec["vol"], page, table):
            if len(r) != 13 or not r[3] or num(r[3][0]) is None:
                continue
            raw.append([c[0] if c else None for c in r])
    size = None
    for x in raw:
        if x[0]:
            size = x[0]
            head = x
        else:
            for j in (1, 2, 6, 7, 8, 9, 10, 11, 12):
                x[j] = head[j]
            if x[4] is None:
                x[4], x[5] = prev[4], prev[5]
        prev = x
        d = num(x[3])
        row = {"designation": f"{size}-{d:g}", "size": size, "d": d, "T_Nm": num(x[1]), "n_max_rpm": num(x[2]),
               "L_Y": num(x[4] or ""), "L_J1": num(x[5] or ""), "D": num(x[6]), "D1": num(x[7]), "b": num(x[8]),
               "b1": num(x[9]), "S": num(x[10]), "inertia_kgm2": num(x[11]), "mass_kg": num(x[12])}
        problems = []
        if not (d and row["D1"] and row["D"] and d < row["D1"] < row["D"]):
            problems.append("d < D1 < D does not hold")
        if not (row["L_Y"] and row["L_J1"] and row["L_J1"] < row["L_Y"]):
            problems.append("J1 length must be shorter than Y length")
        if rows and rows[-1]["size"] == size and d <= rows[-1]["d"]:
            problems.append("bores not increasing within the size")
        if problems:
            row["status"] = "unverified"
            issues.append(f"{row['designation']}: " + "; ".join(problems))
        rows.append(row)
    sizes = [r["size"] for r in rows]
    for a, b in zip(dict.fromkeys(sizes), list(dict.fromkeys(sizes))[1:]):
        ta = next(r["T_Nm"] for r in rows if r["size"] == a)
        tb = next(r["T_Nm"] for r in rows if r["size"] == b)
        if tb <= ta:
            issues.append(f"torque does not grow from {a} to {b}")
    return rows, issues


SPECS += [
    {
        "id": "GB/T 5843",
        "description_zh": "凸缘联轴器（GY 凸肩对中、GYS 对中榫、GYH 对中环三型共用尺寸）：按型号和轴孔直径给出公称转矩、许用转速、Y 型和 J1 型轴孔长度、凸缘外径 D、轮毂外径 D1、凸缘厚 b 与 b1、间隙 S、转动惯量和质量。用于两轴刚性连接的选型和建模。",
        "description_en": "Rigid flange couplings (types GY, GYS and GYH share these sizes): nominal torque, allowed speed, Y and J1 shaft hole lengths, flange diameter D, hub diameter D1, flange widths b and b1, gap S, inertia and mass, by size and shaft bore. Used to select and model rigid shaft-to-shaft joints.",
        "year": 2003, "iso": None,
        "title": "Flange couplings", "title_zh": "凸缘联轴器",
        "family": "flange_coupling", "key": "designation", "vol": 2, "pages": [453, 454],
        "table": "凸缘联轴器（摘自 GB/T 5843—2003）",
        "columns": {"designation": "<size>-<bore>, e.g. GY4-30", "size": "coupling size GY1..GY13 (GYS, GYH alike)", "d": "shaft bore d1 = d2, mm",
                    "T_Nm": "nominal torque, N·m", "n_max_rpm": "allowed speed, r/min", "L_Y": "Y type (long cylindrical) hole length, mm",
                    "L_J1": "J1 type (short) hole length, mm", "D": "flange outside diameter, mm", "D1": "hub diameter, mm",
                    "b": "flange width, mm", "b1": "flange width at the spigot, mm", "S": "gap, mm", "inertia_kgm2": "moment of inertia, kg·m²", "mass_kg": "mass, kg"},
        "extract": flange_couplings,
    },
]


def pin_bush_couplings(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 4323 LT couplings: one line per group of bores (listed as '10、11'); merged cells (hole
    lengths, b, s, A) can span the boundary between two sizes, so blanks take the line above."""
    raw: list[list] = []
    for r in grid(pdf_dir, spec["vol"], spec["pages"][0]):
        if len(r) != 14 or not r[3] or not re.match(r"\d", r[3][0]):
            continue
        raw.append([c[0] if c else None for c in r])
    fill_down(raw, {0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13})
    rows: list[dict] = []
    issues: list[str] = []
    for x in raw:
        for d in (num(t) for t in x[3].split("、")):
            row = {"designation": f"{x[0]}-{d:g}", "size": x[0], "d": d, "T_Nm": num(x[1]), "n_max_rpm": num(x[2]),
                   "L_Y": num(x[4]), "L_J": num(x[5]), "L_rec": num(x[7]), "D": num(x[8]), "b": num(x[9]), "s": num(x[10]),
                   "A": num(x[11]), "mass_kg": num(x[12]), "inertia_kgm2": num(x[13])}
            problems = []
            if not (d and row["D"] and d < row["D"] / 2):
                problems.append("bore must be under half the flange diameter")
            if not (row["L_Y"] and row["L_J"] and row["L_J"] < row["L_Y"]):
                problems.append("J length must be shorter than Y length")
            if problems:
                row["status"] = "unverified"
                issues.append(f"{row['designation']}: " + "; ".join(problems))
            rows.append(row)
    seen = set()
    for r in rows:
        if r["designation"] in seen:
            issues.append(f"duplicate {r['designation']}")
        seen.add(r["designation"])
    return rows, issues


SPECS += [
    {
        "id": "GB/T 4323",
        "description_zh": "弹性套柱销联轴器（LT 基本型）：按型号和轴孔直径给出公称转矩、许用转速、Y 型和 J/J1/Z 型轴孔长度、推荐轴孔长度、外径 D、凸缘宽 b、两半间隙 s、柱销拆装空间 A、质量和转动惯量。常用于电动机与泵、减速器之间的连接。",
        "description_en": "Pin and bush couplings, type LT: nominal torque, allowed speed, Y and J/J1/Z hole lengths, recommended hole length, outside diameter D, flange width b, gap s, pin removal space A, mass and inertia, by size and shaft bore. Common between motors and pumps or gearboxes.",
        "year": 2002, "iso": None,
        "title": "Pin and bush couplings", "title_zh": "弹性套柱销联轴器",
        "family": "pin_bush_coupling", "key": "designation", "vol": 2, "pages": [534],
        "table": "LT 型—基本型联轴器（摘自 GB/T 4323—2002）",
        "columns": {"designation": "<size>-<bore>, e.g. LT5-30", "size": "LT1..LT13", "d": "shaft bore, mm", "T_Nm": "nominal torque, N·m",
                    "n_max_rpm": "allowed speed, r/min", "L_Y": "Y type hole length, mm", "L_J": "J, J1, Z type hole length, mm",
                    "L_rec": "recommended hole length, mm", "D": "outside diameter, mm", "b": "flange width, mm", "s": "gap between halves, mm",
                    "A": "space to withdraw the pins, mm", "mass_kg": "mass, kg", "inertia_kgm2": "moment of inertia, kg·m²"},
        "extract": pin_bush_couplings,
    },
]


OCR_DIR = Path(__file__).resolve().parents[2] / "forgespec_geo" / "data" / "handbook" / "ocr"
_RENAME = {"Cr": "Cr_kN", "C0r": "C0r_kN", "n_grease": "n_grease_rpm", "n_oil": "n_oil_rpm", "W": "mass_kg"}


def _ocr_tables(captions: list[str]) -> list[tuple[int, dict]]:
    """(page, table) for every page of the given captions, continuation pages included."""
    import json

    out, cap = [], None
    for f in sorted(OCR_DIR.glob("v*-p*.json")):
        page = json.loads(f.read_text(encoding="utf-8"))
        for t in page["tables"]:
            cap = t.get("caption") or cap
            if cap in captions:
                out.append((page["page"], t))
    return out


def _bore_codes(core: str) -> set[float]:
    """Bores a designation's digits can stand for: '/22' -> 22; else the last two digits as a
    GB/T 272 bore code (00..03 -> 10/12/15/17, 04.. -> x5), or a last digit for miniature sizes."""
    if "/" in core:
        return {float(core.split("/")[1])}
    out = {float(core[-1])}
    if len(core) >= 3:
        code = int(core[-2:])
        out.add({0: 10.0, 1: 12.0, 2: 15.0, 3: 17.0}.get(code, 5.0 * code))
    return out


def ocr_bearing_table(captions: list[str], width: str, bore_col: str = "d"):
    """Extractor for bearing tables transcribed from page images (data/handbook/ocr). Each printed row
    can name several designations (e.g. NU / NJ / NUP, cylindrical and tapered bore); each becomes
    one row with its variant (the column it came from). Values stay as printed: a dash is null."""

    def extract(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
        rows: list[dict] = []
        issues: list[str] = []
        seen: set[str] = set()
        for page, t in _ocr_tables(captions):
            cols = t["columns"]
            codes = [c for c in cols if c.endswith("型") or c in ("圆柱孔", "圆锥孔")]
            for raw in t["rows"]:
                cell = dict(zip(cols, raw))
                base = {_RENAME.get(c, c): num(cell[c]) if cell[c] not in ("", "—") else None
                        for c in cols if c not in codes}
                for c in codes:
                    code = re.sub(r"\s+", "", cell[c] or "")
                    if code in ("", "—") or code in seen:
                        continue
                    seen.add(code)
                    r = {"designation": code, "variant": c.replace(" 型", "").replace("型", ""), **base}
                    problems = []
                    d, D, w = r.get(bore_col), r.get("D"), r.get(width)
                    if not (d and D and w and d < D and w < D):
                        problems.append(f"{bore_col} < D and {width} < D do not hold")
                    core = re.search(r"\d+(?:/\d+(?:\.\d+)?)?", code)
                    if bore_col == "d" and (not core or d not in _bore_codes(core.group())):
                        problems.append(f"bore {d} does not match the designation")
                    if problems:
                        r["status"] = "unverified"
                        issues.append(f"p{page} {code}: " + "; ".join(problems))
                    rows.append(r)
        return rows, issues

    return extract


_ROLLER = {**_BEARING_COLUMNS, "variant": "type column the designation came from",
           "Cr_kN": "basic dynamic radial load rating, kN", "C0r_kN": "basic static radial load rating, kN",
           "d2": "inner ring shoulder diameter, mm", "D2": "outer ring shoulder diameter, mm"}
_OCR = {"from_ocr": True, "key": "designation", "vol": 2, "extract": None}

SPECS += [
    {**_OCR, "id": "GB/T 283", "year": None, "iso": "ISO 15",
     "description_zh": "圆柱滚子轴承（NU、NJ、NUP、N、NF 型）的外形尺寸 d/D/B、滚子组内径 Fw 或外径 Ew、基本额定载荷、极限转速和安装尺寸，按轴承代号查。用于承受大径向载荷的支承（主轴、齿轮箱）选型和建模。",
     "description_en": "Cylindrical roller bearings (types NU, NJ, NUP, N, NF): boundary dimensions d/D/B, roller set bore Fw or outside diameter Ew, load ratings, limiting speeds and mounting dimensions, keyed by bearing code. Used for heavy radial supports such as spindles and gearboxes.",
     "title": "Rolling bearings - Cylindrical roller bearings - Boundary dimensions", "title_zh": "滚动轴承 圆柱滚子轴承 外形尺寸",
     "family": "cylindrical_roller_bearing", "pages": list(range(1170, 1185)), "table": "圆柱滚子轴承（表 8-2-88、8-2-89，摘自 GB/T 283）",
     "columns": {**_ROLLER, "B": "width, mm", "Fw": "roller set bore (NU, NJ, NUP), mm", "Ew": "roller set outside diameter (N, NF), mm",
                 "r1_min": "side chamfer, mm"},
     "extract": ocr_bearing_table(["8-2-88", "8-2-89"], "B")},
    {**_OCR, "id": "GB/T 281", "year": None, "iso": "ISO 15",
     "description_zh": "调心球轴承（10000 型圆柱孔、10000K 型圆锥孔）的外形尺寸 d/D/B、基本额定载荷、极限转速、计算系数 e/Y 和安装尺寸，按轴承代号查。用于轴挠曲或对中误差较大的支承。",
     "description_en": "Self-aligning ball bearings (type 10000 cylindrical bore, 10000K tapered bore): boundary dimensions d/D/B, load ratings, limiting speeds, load factors e/Y and mounting dimensions, keyed by bearing code. Used where the shaft deflects or is misaligned.",
     "title": "Rolling bearings - Self-aligning ball bearings - Boundary dimensions", "title_zh": "滚动轴承 调心球轴承 外形尺寸",
     "family": "self_aligning_ball_bearing", "pages": list(range(1138, 1146)), "table": "调心球轴承（表 8-2-78，摘自 GB/T 281）",
     "columns": {**_ROLLER, "B": "width, mm", "e": "load factor e", "Y1": "Y for Fa/Fr <= e", "Y2": "Y for Fa/Fr > e", "Y0": "static Y0"},
     "extract": ocr_bearing_table(["8-2-78"], "B")},
    {**_OCR, "id": "GB/T 288", "year": None, "iso": "ISO 15",
     "description_zh": "调心滚子轴承（20000 型圆柱孔、20000K 型圆锥孔）的外形尺寸 d/D/B、基本额定载荷、极限转速、计算系数 e/Y 和安装尺寸，按轴承代号查。用于重载且有对中误差的支承（输送机滚筒、破碎机）。",
     "description_en": "Spherical roller bearings (type 20000 cylindrical bore, 20000K tapered bore): boundary dimensions d/D/B, load ratings, limiting speeds, load factors e/Y and mounting dimensions, keyed by bearing code. Used for heavy, misaligned supports such as conveyor pulleys and crushers.",
     "title": "Rolling bearings - Spherical roller bearings - Boundary dimensions", "title_zh": "滚动轴承 调心滚子轴承 外形尺寸",
     "family": "spherical_roller_bearing", "pages": list(range(1211, 1219)), "table": "调心滚子轴承（表 8-2-97，摘自 GB/T 288）",
     "columns": {**_ROLLER, "B": "width, mm", "B0": "lubrication groove width, mm", "e": "load factor e", "Y1": "Y for Fa/Fr <= e",
                 "Y2": "Y for Fa/Fr > e", "Y0": "static Y0"},
     "extract": ocr_bearing_table(["8-2-97"], "B")},
    {**_OCR, "id": "GB/T 297", "year": 1994, "iso": "ISO 355",
     "description_zh": "单列圆锥滚子轴承（30000 型）的外形尺寸 d/D/T、内圈宽 B、外圈宽 C、基本额定载荷、极限转速、计算系数 e/Y、载荷中心距 a 和安装尺寸，按轴承代号查。用于同时承受径向和单向轴向载荷、通常成对安装的支承（轮毂、减速器）。",
     "description_en": "Single-row tapered roller bearings (type 30000): boundary dimensions d/D/T, cone width B, cup width C, load ratings, limiting speeds, load factors e/Y, load centre a and mounting dimensions, keyed by bearing code. Used in pairs for combined radial and axial loads (wheel hubs, gearboxes).",
     "title": "Rolling bearings - Tapered roller bearings - Boundary dimensions", "title_zh": "滚动轴承 圆锥滚子轴承 外形尺寸",
     "family": "tapered_roller_bearing", "pages": list(range(1225, 1237)), "table": "单列圆锥滚子轴承（表 8-2-99，摘自 GB/T 297—1994）",
     "columns": {**_ROLLER, "T": "overall width, mm", "B": "cone (inner ring) width, mm", "C": "cup (outer ring) width, mm",
                 "e": "load factor e", "Y": "dynamic Y", "Y0": "static Y0", "a": "load centre distance from the back face, mm",
                 "r1_min": "cup chamfer, mm", "db_max": "shaft abutment max, mm", "Da_min": "housing abutment min, mm",
                 "Db_min": "cup back abutment min, mm", "a1_min": "cup back clearance min, mm", "a2_min": "cone front clearance min, mm",
                 "rb_max": "housing fillet max, mm"},
     "extract": ocr_bearing_table(["8-2-99"], "T")},
    {**_OCR, "id": "GB/T 299", "year": None, "iso": None,
     "description_zh": "双列圆锥滚子轴承（350000 型）的外形尺寸 d/D/B1、外圈宽 C1、基本额定载荷、极限转速和计算系数，按轴承代号查。用于轧机、起重设备等重载双向轴向支承。",
     "description_en": "Double-row tapered roller bearings (type 350000): boundary dimensions d/D/B1, cup width C1, load ratings, limiting speeds and load factors, keyed by bearing code. Used for heavy two-way axial supports in mills and cranes.",
     "title": "Rolling bearings - Double row tapered roller bearings - Boundary dimensions", "title_zh": "滚动轴承 双列圆锥滚子轴承 外形尺寸",
     "family": "tapered_roller_bearing", "pages": list(range(1237, 1244)), "table": "双列圆锥滚子轴承（表 8-2-100，摘自 GB/T 299）",
     "columns": {**_ROLLER, "B1": "overall width, mm", "C1": "cup width, mm", "b1": "lubrication groove width, mm",
                 "e": "load factor e", "Y1": "Y for Fa/Fr <= e", "Y2": "Y for Fa/Fr > e", "Y0": "static Y0"},
     "extract": ocr_bearing_table(["8-2-100"], "B1")},
    {**_OCR, "id": "GB/T 300", "year": None, "iso": None,
     "description_zh": "四列圆锥滚子轴承（380000 型）的外形尺寸 d/D/T、基本额定载荷、极限转速和计算系数，按轴承代号查。用于轧机辊颈等极重载支承。",
     "description_en": "Four-row tapered roller bearings (type 380000): boundary dimensions d/D/T, load ratings, limiting speeds and load factors, keyed by bearing code. Used for very heavy supports such as rolling mill roll necks.",
     "title": "Rolling bearings - Four row tapered roller bearings - Boundary dimensions", "title_zh": "滚动轴承 四列圆锥滚子轴承 外形尺寸",
     "family": "tapered_roller_bearing", "pages": [1244, 1245, 1246], "table": "四列圆锥滚子轴承（表 8-2-101，摘自 GB/T 300）",
     "columns": {**_ROLLER, "T": "overall width, mm", "b1": "groove width, mm", "b2": "groove width, mm", "a1": "clearance, mm",
                 "e": "load factor e", "Y1": "Y for Fa/Fr <= e", "Y2": "Y for Fa/Fr > e", "Y0": "static Y0"},
     "extract": ocr_bearing_table(["8-2-101"], "T")},
]


O_RING_SECTIONS = (1.8, 2.65, 3.55, 5.3, 7.0)


def o_rings(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 3452.1 O-rings: each printed line holds two (d1, tolerance) entries side by side, each
    with a cross mark under every section d2 it comes in; one row per (d1, d2) pair."""
    rows: list[dict] = []
    issues: list[str] = []
    entries: list[tuple[float, float, list[bool]]] = []
    for page in spec["pages"]:
        left, right = [], []
        for r in grid(pdf_dir, spec["vol"], page):
            if len(r) != 14:
                continue
            for half, out in ((r[:7], left), (r[7:], right)):
                d1 = num(half[0][0]) if half[0] else None
                if d1 is None:
                    continue
                out.append((d1, num(half[1][0]) if half[1] else None, [bool(c and c[0] == "×") for c in half[2:]]))
        entries += left + right  # the left half runs down the page, then the right half
    prev = 0.0
    for d1, tol, marks in entries:
        if d1 <= prev:
            issues.append(f"d1 {d1:g} does not increase (after {prev:g})")
        prev = d1
        if not any(marks):
            issues.append(f"d1 {d1:g}: no cross section marked")
        for d2, on in zip(O_RING_SECTIONS, marks):
            if on:
                rows.append({"designation": f"{d1:g}x{d2:g}", "d1": d1, "d1_tol": tol, "d2": d2,
                             "d2_tol": {1.8: 0.08, 2.65: 0.09, 3.55: 0.10, 5.3: 0.13, 7.0: 0.15}[d2]})
    # ISO 3601-1 class B tolerance on d1: ±(0.009 d1^0.95 + 0.11). A printed value off by more than
    # rounding keeps the printed value and gets a note; the tolerance does not change the model.
    for r in rows:
        calc = 0.009 * r["d1"] ** 0.95 + 0.11
        if r["d1_tol"] is None:
            issues.append(f"d1 {r['d1']:g}: tolerance missing")
        elif abs(r["d1_tol"] - calc) > 0.015:
            r["note"] = f"printed d1 tolerance ±{r['d1_tol']:g}; ISO 3601-1 formula gives ±{calc:.2f}"
    return rows, issues


def o_ring_grooves(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 3452.3 groove dimensions by O-ring section: radial glands (table 11-5-14: widths b for
    pneumatic and for hydraulic/static, b1/b2 with one or two back-up rings, depths t for piston and
    rod glands by service, chamfer Z) and axial (face) glands (11-5-15: width b, depth h)."""
    radial = grid(pdf_dir, spec["vol"], spec["pages"][0], 0)
    axial = grid(pdf_dir, spec["vol"], spec["pages"][0], 1)
    v = lambda r, i: num(r[i][0])  # noqa: E731
    rows, issues = [], []
    for k, d2 in enumerate(O_RING_SECTIONS):
        i = 3 + k
        r = {"designation": f"{d2:g}", "d2": d2,
             "b_pneumatic": v(radial[1], i), "b": v(radial[2], i), "b1": v(radial[3], i), "b2": v(radial[4], i),
             "t_piston_hydraulic": v(radial[5], i), "t_piston_pneumatic": v(radial[6], i), "t_piston_static": v(radial[7], i),
             "t_rod_hydraulic": v(radial[8], i), "t_rod_pneumatic": v(radial[9], i), "t_rod_static": v(radial[10], i),
             "Z_min": v(radial[11], i), "b_axial": num(axial[1][1 + k][0]), "h_axial": num(axial[2][1 + k][0])}
        ts = [r[x] for x in r if x.startswith("t_")]
        if any(x is None for x in r.values()):
            issues.append(f"d2 {d2:g}: missing value")
        elif not (all(t < d2 for t in ts) and d2 < r["b"] < r["b1"] < r["b2"] and r["h_axial"] < d2 < r["b_axial"]):
            issues.append(f"d2 {d2:g}: depth must be under d2 and width over it (seal squeeze and room to deform)")
        rows.append(r)
    return rows, issues


SPECS += [
    {
        "id": "GB/T 3452.1", "year": 2005, "iso": "ISO 3601-1",
        "description_zh": "液压、气动用 O 形橡胶密封圈的尺寸系列：内径 d1 及其公差、截面直径 d2（1.8、2.65、3.55、5.3、7）及其公差，按“d1×d2”查。表中每个 d1 只与部分截面配套，不在表中的组合不是标准 O 形圈。",
        "description_en": "O-rings for hydraulic and pneumatic use: inside diameter d1 with tolerance and cross section d2 (1.8, 2.65, 3.55, 5.3, 7) with tolerance, keyed by d1 x d2. Each d1 comes only in some sections; a pair not in the table is not a standard O-ring.",
        "title": "Fluid power systems - O-rings - Inside diameters, cross-sections, tolerances and designation codes",
        "title_zh": "液压气动用 O 形橡胶密封圈 尺寸及公差", "family": "o_ring", "key": "designation", "vol": 3,
        "pages": [388, 389, 390, 391], "table": "O 形橡胶密封圈尺寸及公差（表 11-5-5，摘自 GB/T 3452.1—2005）",
        "columns": {"designation": "d1 x d2, e.g. 50x3.55", "d1": "inside diameter, mm", "d1_tol": "d1 tolerance ±, mm",
                    "d2": "cross section diameter, mm", "d2_tol": "d2 tolerance ±, mm",
                    "note": "present when the printed d1 tolerance differs from the ISO 3601-1 formula"},
        "extract": o_rings,
    },
    {
        "id": "GB/T 3452.3", "year": 2005, "iso": "ISO 3601-2",
        "description_zh": "O 形圈沟槽尺寸：按截面直径 d2 给出径向密封沟槽宽度 b（气动动密封、液压动密封或静密封，以及带一个、两个挡圈时的 b1、b2）、活塞和活塞杆沟槽深度 t（液压动密封、气动动密封、静密封）、最小导角长度 Z，以及轴向（端面）密封沟槽宽度和深度。活塞沟槽底径 d3 = d4 − 2t，活塞杆沟槽底径 d6 = d5 + 2t。",
        "description_en": "O-ring gland dimensions by cross section d2: radial gland width b (pneumatic dynamic; hydraulic dynamic or static; b1, b2 with one or two back-up rings), piston and rod gland depth t (hydraulic dynamic, pneumatic dynamic, static), minimum lead-in chamfer Z, and axial (face) gland width and depth. Piston groove diameter d3 = d4 - 2t, rod groove diameter d6 = d5 + 2t.",
        "title": "Fluid power systems - O-rings - Housing dimensions for general applications",
        "title_zh": "液压气动用 O 形橡胶密封圈 沟槽尺寸", "family": "o_ring_groove", "key": "designation", "vol": 3,
        "pages": [415], "table": "径向密封沟槽尺寸（表 11-5-14）和轴向密封沟槽尺寸（表 11-5-15），摘自 GB/T 3452.3—2005",
        "columns": {"designation": "cross section d2", "d2": "O-ring cross section, mm", "b_pneumatic": "radial groove width, pneumatic dynamic, mm",
                    "b": "radial groove width, hydraulic dynamic or static, mm", "b1": "width with one back-up ring, mm",
                    "b2": "width with two back-up rings, mm", "t_piston_hydraulic": "piston groove depth, hydraulic dynamic, mm",
                    "t_piston_pneumatic": "piston groove depth, pneumatic dynamic, mm", "t_piston_static": "piston groove depth, static, mm",
                    "t_rod_hydraulic": "rod groove depth, hydraulic dynamic, mm", "t_rod_pneumatic": "rod groove depth, pneumatic dynamic, mm",
                    "t_rod_static": "rod groove depth, static, mm", "Z_min": "minimum lead-in chamfer length, mm",
                    "b_axial": "axial (face) groove width, mm", "h_axial": "axial (face) groove depth, mm"},
        "extract": o_ring_grooves,
    },
]


V_GROOVES = ("Y", "Z", "SPZ", "A", "SPA", "B", "SPB", "C", "SPC", "D", "E")


def v_pulley_grooves(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 10412 groove sections (datum width system) from the transcribed page: a printed line
    names a classical (普通) or a narrow (窄) groove type; the groove angle phi is 32/34/36/38 deg by
    datum diameter, kept as the printed limits."""
    rows, issues = [], []
    for page, t in _ocr_tables(["14-1-9"]):
        if "GB/T 10412" not in (t.get("standard") or ""):
            continue
        cols = t["columns"]
        for raw in t["rows"]:
            c = dict(zip(cols, raw))
            g = c["普通V带轮槽型"] if c["普通V带轮槽型"] not in ("", "—") else c["窄V带轮槽型"]
            lim = {a: c[f"φ{a}"] for a in (32, 34, 36, 38) if c[f"φ{a}"] not in ("", "—")}
            r1, r2 = (num(x) for x in c["r2"].split("～"))
            r = {"designation": g, "narrow": g.startswith("SP"), "bd": num(c["bd"]), "ha_min": num(c["ha_min"]), "hf_min": num(c["hf_min"]),
                 "e": num(c["e"]), "e_tol": num(c["e_tol"].lstrip("±")), "f_min": num(c["f_min"]), "delta_min": num(c["δ_min"]),
                 "r2_min": r1, "r2_max": r2, "dd_min": num(c["dd_min"]),
                 "phi_limits": {str(a): v for a, v in lim.items()}}
            if not (r["ha_min"] < r["hf_min"] and r["bd"] < r["e"] and r["f_min"] < r["e"] and r["dd_min"]):
                r["status"] = "unverified"
                issues.append(f"p{page} {g}: ha < hf, bd < e, f < e do not hold")
            rows.append(r)
    widths = [r["bd"] for r in rows]
    if widths != sorted(widths):
        issues.append("datum widths do not grow from Y to E")
    return rows, issues


def v_pulley_diameters(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Table 14-1-10 datum diameter series: the grid stacks the marks without their rows, so read
    word positions instead. Each half of the page has a dd column and one column per groove pair
    (Y, Z/SPZ, A/SPA, B/SPB, C/SPC, D, E); "+" means classical belts only, "·" classical and narrow,
    no mark not recommended."""
    import unicodedata

    from extract import doc

    words = [(w[0], w[1], unicodedata.normalize("NFKC", w[4]).strip()) for w in doc(pdf_dir, spec["vol"])[spec["pages"][0] - 1].get_text("words")]
    heads = [(x, y, t) for x, y, t in words if t in ("Y", "Z", "A", "B", "C", "D", "E") and 90 < y < 105]
    groups = {"Y": ("Y",), "Z": ("Z", "SPZ"), "A": ("A", "SPA"), "B": ("B", "SPB"), "C": ("C", "SPC"), "D": ("D",), "E": ("E",)}
    rows, issues = [], []
    for half in (0, 1):
        cols = sorted((x, t) for x, _, t in heads if (x > 280) == bool(half))
        dd_x = 55 + 223 * half
        dds = [(y, num(t)) for x, y, t in words if abs(x - dd_x) < 8 and y > 115 and num(t) is not None]
        for y, dd in dds:
            r = {"designation": f"{dd:g}", "dd": dd}
            for cx, head in cols:
                mark = next((t for x, my, t in words if t in ("+", "·") and abs(my - y) < 2.5 and abs(x - cx) < 6), None)
                for g in groups[head]:
                    narrow = g.startswith("SP")
                    r[g] = mark == "·" if narrow else mark in ("+", "·")
            rows.append(r)
    rows.sort(key=lambda r: r["dd"])
    if len({r["dd"] for r in rows}) != len(rows):
        issues.append("duplicate diameters")
    for g in V_GROOVES:
        if not any(r[g] for r in rows):
            issues.append(f"no diameter marked for {g}")
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 10412", "year": 2002, "iso": "ISO 4183",
     "description_zh": "普通和窄 V 带轮（基准宽度制）轮槽截面尺寸：按槽型（Y、Z、A、B、C、D、E 和 SPZ、SPA、SPB、SPC）给出基准宽度 bd、基准线上槽深 ha、下槽深 hf、槽间距 e 及偏差、槽边距 f、最小轮缘厚 δ、圆角 r2、最小基准直径，以及轮槽角 φ（32°/34°/36°/38°）对应的基准直径范围。用于 V 带轮建模和校核。",
     "description_en": "Groove sections of classical and narrow V-belt pulleys (datum width system) by groove type (Y, Z, A, B, C, D, E; SPZ, SPA, SPB, SPC): datum width bd, depths above and below the datum line, groove pitch e with tolerance, edge distance f, minimum rim thickness, fillet r2, minimum datum diameter and the datum diameter ranges for groove angles 32/34/36/38 deg. Used to model and check V-belt pulleys.",
     "title": "Belt drives - Pulleys and V-ribbed pulleys - Groove sections (datum system)", "title_zh": "带传动 普通和窄 V 带轮 轮槽截面尺寸（基准宽度制）",
     "family": "v_belt_pulley", "pages": [808], "table": "轮槽截面尺寸（表 14-1-9，摘自 GB/T 10412—2002）", "vol": 3,
     "columns": {"designation": "groove type", "narrow": "narrow (SP) section", "bd": "datum width, mm", "ha_min": "groove depth above datum, min, mm",
                 "hf_min": "groove depth below datum, min, mm", "e": "groove pitch, mm", "e_tol": "pitch tolerance ±, mm", "f_min": "edge distance, min, mm",
                 "delta_min": "rim thickness, min, mm", "r2_min": "fillet, min, mm", "r2_max": "fillet, max, mm", "dd_min": "minimum datum diameter, mm",
                 "phi_limits": "groove angle (deg) -> datum diameter range as printed"},
     "extract": v_pulley_grooves},
    {"id": "GB/T 10412 diameters", "year": 2002, "iso": None, "key": "designation", "vol": 3,
     "description_zh": "普通和窄 V 带轮（基准宽度制）基准直径系列（表 14-1-10）：每个基准直径 dd 标出可用的槽型。带“+”的只适用于普通 V 带，带“·”的普通 V 带和窄 V 带都适用，未标的不推荐。用于把带轮直径取到标准值。",
     "description_en": "Datum diameter series of classical and narrow V-belt pulleys (table 14-1-10): for each datum diameter dd, the groove types it is used with (true when marked; narrow SP grooves only where marked for both). Used to round a pulley diameter to a standard value.",
     "title": "V-belt pulleys - Datum diameter series", "title_zh": "普通和窄 V 带轮 基准直径系列",
     "family": "v_belt_pulley", "pages": [809], "table": "普通和窄 V 带轮（基准宽度制）直径系列（表 14-1-10）",
     "columns": {"designation": "datum diameter dd", "dd": "datum diameter, mm", **{g: f"recommended for {g} grooves" for g in V_GROOVES}},
     "extract": v_pulley_diameters},
]


def _stacked(pdf_dir: Path, vol: int, page: int, names: list[str]) -> list[dict]:
    """A table whose data row stacks one value per item in every column (all columns equally long)."""
    cols = grid(pdf_dir, vol, page)[-1]
    if len(cols) != len(names) or len({len(c) for c in cols}) != 1:
        raise ValueError(f"p{page}: expected {len(names)} equally long columns")
    return [{n: (c[i] if n == "designation" else num(c[i])) for n, c in zip(names, cols)} for i in range(len(cols[0]))]


def roller_chains(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 1243 short-pitch roller chains (table 14-2-1, two pages joined by chain number)."""
    a = _stacked(pdf_dir, spec["vol"], 900, ["designation", "p", "d1", "b1", "d2", "d3", "h1", "h2", "h3", "l1", "l2", "c", "pt"])
    b = _stacked(pdf_dir, spec["vol"], 901, ["designation", "b2", "b3", "b4", "b5", "b6", "b7", "F_measure_1_N", "F_measure_2_N",
                                             "F_measure_3_N", "Q1_kN", "Q2_kN", "Q3_kN"])
    issues: list[str] = []
    if [r["designation"] for r in a] != [r["designation"] for r in b]:
        return [], ["the two pages list different chain numbers"]
    rows = []
    for x, y in zip(a, b):
        r = {**x, **y}
        problems = []
        if not (r["d2"] < r["d3"] < r["d1"] < r["p"] and r["b1"] < r["b2"] <= r["b3"] and r["h2"] <= r["h1"]):
            problems.append("d2 < d3 < d1 < p, b1 < b2 <= b3 and h2 <= h1 do not hold")
        widths = [r[k] for k in ("b4", "b5", "b6") if r[k] is not None]
        if widths != sorted(widths):
            # a printed pin width out of order is dropped, the row stays usable (the model does not use b4..b6)
            r["note"] = f"printed b4..b6 {widths} not increasing; b4 dropped (ISO 606 gives a value below b5)"
            r["b4"] = None
        if problems:
            r["status"] = "unverified"
            issues.append(f"{r['designation']}: " + "; ".join(problems))
        rows.append(r)
    return rows, issues


SPECS += [
    {
        "id": "GB/T 1243", "year": 2006, "iso": "ISO 606",
        "description_zh": "短节距传动用精密滚子链（A、B 系列）主要尺寸和抗拉载荷，按链号查：节距 p、滚子直径 d1、内链节内宽 b1、销轴直径 d2、套筒孔径 d3、链条通道高度 h1、内外链板高度 h2/h3、排距 pt、内链节外宽 b2、外链节内宽 b3、销轴全宽 b4–b6、测量力和单/双/三排抗拉载荷。用于链条和链轮建模及链传动校核。",
        "description_en": "Short-pitch transmission precision roller chains (A and B series), main dimensions and tensile strength by chain number: pitch p, roller diameter d1, inner width b1, pin diameter d2, bush bore d3, chain path depth h1, plate depths h2/h3, transverse pitch pt, inner link outer width b2, outer link inner width b3, pin lengths b4-b6, measuring force and tensile strength for one to three strands. Used to model chains and sprockets and to check chain drives.",
        "title": "Short-pitch transmission precision roller chains", "title_zh": "传动用短节距精密滚子链",
        "family": "roller_chain", "key": "designation", "vol": 3, "pages": [900, 901],
        "table": "滚子链基本参数与尺寸（表 14-2-1，摘自 GB/T 1243—2006）",
        "columns": {"designation": "ISO chain number", "p": "pitch, mm", "d1": "roller diameter max, mm", "b1": "inner width min, mm",
                    "d2": "pin diameter max, mm", "d3": "bush bore min, mm", "h1": "chain path depth min, mm", "h2": "inner plate depth max, mm",
                    "h3": "outer or intermediate plate depth max, mm", "l1": "cranked link dimension min, mm", "l2": "cranked link dimension min, mm",
                    "c": "clearance, mm", "pt": "transverse pitch, mm (null for single-strand-only chains)", "b2": "inner link outer width max, mm",
                    "b3": "outer link inner width min, mm", "b4": "pin length, simple chain, max, mm", "b5": "pin length, duplex, max, mm",
                    "b6": "pin length, triplex, max, mm", "b7": "additional width for the joint fastener max, mm",
                    "F_measure_1_N": "measuring force, simplex, N", "F_measure_2_N": "measuring force, duplex, N", "F_measure_3_N": "measuring force, triplex, N",
                    "Q1_kN": "tensile strength min, simplex, kN", "Q2_kN": "tensile strength min, duplex, kN", "Q3_kN": "tensile strength min, triplex, kN",
                    "note": "present when a printed value was dropped"},
        "extract": roller_chains,
    },
]


INVENTORY = Path(__file__).resolve().parents[2] / "forgespec_geo" / "data" / "handbook"


def _inventory_rows(table: str) -> list[list[list[str]]]:
    """Printed rows of a handbook table from the inventory (first tier, cells as printed)."""
    import json

    f = next(INVENTORY.glob(f"*/{table}.json"))
    b = json.loads(f.read_text(encoding="utf-8"))
    return [r for s in b["segments"] for t in s.get("tables", []) for r in t["rows"]]


def _cell(r, i) -> str:
    return " ".join(r[i]).strip() if i < len(r) else ""


def _nums(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


TRAPEZOID = ("MXL", "XXL", "XL", "L", "H", "XH", "XXH")
ARC = ("3M", "5M", "8M", "14M", "20M")


def timing_belts(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Synchronous belts and pulleys, one row per belt type: belt tooth and widths (table 14-1-51),
    pulley groove (14-1-57 straight-sided for the trapezoidal types, 14-1-58 for the arc-tooth
    types), pulley widths (14-1-61). Merged cells print once: a blank 2beta takes the type above, a
    blank tip radius equals the root radius."""
    rows: dict[str, dict] = {}
    issues: list[str] = []
    belt = _inventory_rows("14-1-51")
    beta = None
    for i, r in enumerate(belt):
        t = _cell(r, 1)
        if t in TRAPEZOID:
            beta = num(_cell(r, 3)) or beta
            rr = num(_cell(r, 6))
            widths = [num(_cell(r, j)) for j in range(13, len(r)) if num(_cell(r, j))]
            codes = [_cell(belt[i + 1], j) for j in range(13, len(r)) if num(_cell(r, j))]
            rows[t] = {"designation": t, "system": "trapezoidal", "pb": num(_cell(r, 2)), "two_beta": beta, "s": num(_cell(r, 4)),
                       "ht": num(_cell(r, 5)), "rr": rr, "ra": num(_cell(r, 7)) or rr, "hs": num(_cell(r, 9)), "widths": widths, "width_codes": codes}
        elif t in ARC:
            beta = num(_cell(r, 4)) or beta
            rr = _nums(_cell(r, 8))
            widths = [num(_cell(r, j)) for j in range(13, len(r)) if num(_cell(r, j))]
            rows[t] = {"designation": t, "system": "arc", "pb": num(_cell(r, 2)), "two_beta": beta, "s": num(_cell(r, 5)), "ht": num(_cell(r, 6)),
                       "rr": sum(rr) / len(rr), "ra": num(_cell(r, 9)), "hs": num(_cell(r, 10)), "widths": widths, "width_codes": [f"{w:g}" for w in widths]}
    # pulley grooves, straight-sided (14-1-57): columns follow the type header row of that block
    cut = _inventory_rows("14-1-57")
    head = next(k for k, r in enumerate(cut) if _cell(r, 0).startswith("直") or (_cell(r, 1) == "型号" and k > 0))
    types = {_cell(cut[head], j): j for j in range(2, len(cut[head])) if _cell(cut[head], j) in TRAPEZOID}
    phi = None
    for j_t, j in sorted(types.items(), key=lambda x: x[1]):
        get = lambda name: next(_cell(r, j) for r in cut[head:] if _cell(r, 1).startswith(name))  # noqa: E731
        phi = (_nums(get("齿槽半角")) or [phi])[0]
        g = rows[j_t]
        g.update({"pulley_bw": _nums(get("齿槽底宽"))[0], "pulley_hg": _nums(get("齿槽深"))[0], "pulley_phi": phi,
                  "pulley_rb": _nums(get("齿根圆角"))[0], "pulley_rt": _nums(get("齿顶圆角"))[0]})
    two_delta = [_nums(_cell(r, j)) for r in cut[head:] if _cell(r, 1).startswith("两倍节顶距") for j in sorted(types.values())]
    last = None
    for (t, _), v in zip(sorted(types.items(), key=lambda x: x[1]), two_delta):
        last = v[0] if v else last  # merged: XXL and XL share MXL's 0.508
        rows[t]["two_delta"] = last
    arc = _inventory_rows("14-1-58")[1]
    cols = [_cell(arc, j).split() for j in range(2, 10)]
    for k, t in enumerate(cols[0]):
        rt = _nums(cols[4][k].replace("~", " "))  # columns: type, pb, hg, R, rt, s, 2delta, 2beta
        rows[t].update({"pulley_hg": float(cols[2][k]), "pulley_R": float(cols[3][k]), "pulley_rt": sum(rt) / 2,
                        "pulley_sg": float(cols[5][k]), "two_delta": float(cols[6][k])})
    # pulley widths (14-1-61): b''f (no flange) by width, two type blocks per printed line
    for r in _inventory_rows("14-1-61"):
        for j0 in (2, 10):
            t = _cell(r, j0)
            if t in TRAPEZOID:
                nominal, bff = _nums(_cell(r, j0 + 2)), _nums(_cell(r, j0 + 5))
                if nominal and len(nominal) == len(bff):
                    rows[t]["pulley_width"] = dict(zip([f"{w:g}" for w in nominal], bff))
            elif t in ARC:
                nominal, bff = _nums(_cell(r, j0 + 1)), _nums(_cell(r, j0 + 6))
                if nominal and len(nominal) == len(bff):
                    rows[t]["pulley_width"] = dict(zip([f"{w:g}" for w in nominal], bff))
    out = []
    for t in (*TRAPEZOID, *ARC):
        r = rows.get(t)
        if r is None:
            issues.append(f"{t}: not found")
            continue
        missing = [k for k in ("pb", "s", "ht", "hs", "pulley_hg", "two_delta", "pulley_width") if not r.get(k)]
        problems = [f"missing {missing}"] if missing else []
        if not missing and not (r["ht"] < r["hs"] and r["s"] < r["pb"] and r["pulley_hg"] > r["ht"] * 0.9):
            problems.append("ht < hs, s < pb and groove depth ~ tooth height do not hold")
        if not missing and not {f"{w:g}" for w in r["widths"]} <= set(r["pulley_width"]):
            problems.append(f"belt widths {r['widths']} without a pulley width in {sorted(r['pulley_width'])}")
        if problems:
            r["status"] = "unverified"
            issues.append(f"{t}: " + "; ".join(problems))
        out.append(r)
    return out, issues


SPECS += [
    {
        "id": "GB/T 11616", "year": 2013, "iso": "ISO 5296",
        "description_zh": "同步带与同步带轮（周节制梯形齿 MXL–XXH，GB/T 11616/11361；圆弧齿 3M–20M，JB/T 7512）：按型号给出节距、带齿形（齿形角、齿根厚、齿高、圆角）、带高、标准带宽，带轮齿槽（槽底宽、槽深、槽半角或槽圆弧半径、圆角）、两倍节顶距 2δ 和各带宽对应的带轮宽度。带轮节径 d = z·pb/π，外径 d0 = d − 2δ。",
        "description_en": "Synchronous belts and pulleys (trapezoidal MXL to XXH, GB/T 11616/11361; arc tooth 3M to 20M, JB/T 7512) by type: pitch, belt tooth (angle, root thickness, height, radii), belt height, standard widths; pulley groove (bottom width, depth, half angle or arc radius, radii), twice the pitch line differential 2delta and pulley width per belt width. Pitch diameter d = z pb / pi, outside diameter d0 = d - 2 delta.",
        "title": "Synchronous belt drives - Belts and pulleys", "title_zh": "同步带传动 带和带轮",
        "family": "timing_pulley", "key": "designation", "vol": 3, "pages": [844, 845, 849, 850, 851, 857],
        "table": "同步带齿形与齿宽（表 14-1-51）、带轮齿廓（表 14-1-57、14-1-58）、带轮宽度（表 14-1-61）",
        "columns": {"designation": "belt type", "system": "trapezoidal or arc", "pb": "pitch, mm", "two_beta": "belt tooth angle, deg",
                    "s": "belt tooth root thickness, mm", "ht": "belt tooth height, mm", "rr": "root radius, mm", "ra": "tip radius, mm",
                    "hs": "belt height, mm", "widths": "standard belt widths, mm", "width_codes": "width codes",
                    "pulley_bw": "groove bottom width (trapezoidal), mm", "pulley_hg": "groove depth, mm", "pulley_phi": "groove half angle (trapezoidal), deg",
                    "pulley_rb": "groove bottom radius, mm", "pulley_rt": "groove tip radius, mm", "pulley_R": "groove arc radius (arc tooth), mm",
                    "pulley_sg": "groove width (arc tooth), mm", "two_delta": "twice the pitch line differential, mm",
                    "pulley_width": "belt width -> pulley width without flanges b''f, mm"},
        "extract": timing_belts,
    },
]


CLASSICAL_V = ("Y", "Z", "A", "B", "C", "D", "E")
NARROW_V = ("SPZ", "SPA", "SPB", "SPC")


def v_belt_lengths(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Datum lengths and length factor KL of classical and narrow V-belts (table 14-1-22). The
    printed grid merges cells, so read positions: a header line names the belt types, each line
    below holds datum lengths (integers) and KL values (two decimals); a KL value belongs to the
    header nearest its centre. A length listed with a KL for a type is a standard length of it."""
    import unicodedata

    from extract import doc, positioned_numbers

    page = spec["pages"][0]
    words = doc(pdf_dir, spec["vol"])[page - 1].get_text("words")
    nums = positioned_numbers(pdf_dir, spec["vol"], page)
    rows, issues = [], []
    for types, y0, y1 in ((CLASSICAL_V, 190, 352), (NARROW_V, 358, 485)):
        heads = [((w[0] + w[2]) / 2, unicodedata.normalize("NFKC", w[4])) for w in words if y0 <= w[1] <= y0 + 12 and unicodedata.normalize("NFKC", w[4]) in types]
        lines: dict[float, list] = {}
        for x, y, t in nums:
            if y0 + 12 < y < y1:
                lines.setdefault(y, []).append((x, t))
        for y, items in sorted(lines.items()):
            items.sort()
            length = None
            for x, t in items:
                if "." not in t:
                    length = float(t)
                    continue
                cx = x + 2.2 * len(t)
                h = min(heads, key=lambda hd: abs(hd[0] - cx))
                if abs(h[0] - cx) > 9 or length is None:
                    issues.append(f"p{page} y{y}: KL {t} not under a type column")
                    continue
                rows.append({"designation": f"{h[1]}-{length:g}", "type": h[1], "Ld": length, "KL": float(t)})
    for t in (*CLASSICAL_V, *NARROW_V):
        kl = [r["KL"] for r in sorted((r for r in rows if r["type"] == t), key=lambda r: r["Ld"])]
        if len(kl) < 5:
            issues.append(f"{t}: only {len(kl)} lengths")
        elif any(b < a for a, b in zip(kl, kl[1:])):
            issues.append(f"{t}: KL does not grow with length")
    seen = set()
    for r in rows:
        if r["designation"] in seen:
            issues.append(f"duplicate {r['designation']}")
        seen.add(r["designation"])
    return rows, issues


SPECS += [
    {
        "id": "GB/T 11544 lengths", "year": 2012, "iso": "ISO 4184",
        "description_zh": "普通 V 带（Y、Z、A、B、C、D、E）和基准宽度制窄 V 带（SPZ、SPA、SPB、SPC）的标准基准长度 Ld 及带长修正系数 KL（表 14-1-22）。某型号在某长度下有 KL 值，即该长度是这一型号的标准带长。用于把计算带长圆整到标准长度并求修正系数。",
        "description_en": "Standard datum lengths Ld of classical (Y to E) and narrow (SPZ to SPC) V-belts with the length factor KL (table 14-1-22). A length with a KL for a type is a standard length of that type. Used to round a computed belt length to a standard one and to rate the belt.",
        "title": "V-belts - Datum lengths and length factor", "title_zh": "V 带基准长度及带长修正系数",
        "family": "v_belt", "key": "designation", "vol": 3, "pages": [827], "table": "带长修正系数 KL（表 14-1-22）",
        "columns": {"designation": "<type>-<Ld>", "type": "belt type", "Ld": "datum length, mm", "KL": "length factor"},
        "extract": v_belt_lengths,
    },
]


def v_belt_wrap_factor(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Wrap angle factor Ka (table 14-1-21): angles (90..180 in steps of 5) above their factors; each
    factor is the decimal just below its angle."""
    from extract import positioned_numbers

    nums = [(x, y, t) for x, y, t in positioned_numbers(pdf_dir, spec["vol"], spec["pages"][0]) if 75 < y < 145]
    angles = [(x, y, float(t)) for x, y, t in nums if "." not in t and t != "—" and 90 <= float(t) <= 180 and float(t) % 5 == 0]
    factors = [(x, y, float(t)) for x, y, t in nums if "." in t]
    rows, issues = [], []
    for xa, ya, a in angles:
        below = [f for f in factors if 0 < f[1] - ya < 25]
        if not below:
            issues.append(f"angle {a:g}: no factor below")
            continue
        f = min(below, key=lambda f: abs(f[0] - xa))
        rows.append({"designation": f"{a:g}", "alpha_deg": a, "Ka": f[2]})
    rows.sort(key=lambda r: -r["alpha_deg"])
    if [r["alpha_deg"] for r in rows] != [180 - 5 * k for k in range(19)] or any(b["Ka"] > a["Ka"] for a, b in zip(rows, rows[1:])):
        issues.append("angles not 180..90 in 5 deg steps, or Ka not falling with the angle")
    return rows, issues


def v_belt_ratings(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Basic power ratings P1 (kW) of one belt at i = 1 by small datum diameter and speed: classical
    belts from table 14-1-18 read by word position (the grid merges cells), narrow belts from the
    transcribed table 14-1-19, which also gives P1 at i = 1.5 and i >= 3. Increments dP1 of table
    14-1-18 are printed in merged cells spanning several speeds and are not read: ratings at i = 1
    are conservative for i > 1."""
    from extract import positioned_numbers

    rows, issues = [], []
    first_dd = {"Y": 20, "Z": 50, "A": 75, "B": 125, "C": 200, "D": 355, "E": 500}
    order = list(first_dd)
    block = None
    for page in spec["classical_pages"]:
        lines: dict[float, list] = {}
        for x, y, t in positioned_numbers(pdf_dir, spec["vol"], page):
            lines.setdefault(y, []).append((x, t))
        for y in sorted(lines):
            items = sorted(lines[y])
            left = [(x, t) for x, t in items if x < 300]
            if any(t == "2.00" for x, t in items if x > 400) and left and all("." not in t for _, t in left):
                merged = []  # header: "31", "5" printed apart is 31.5
                for x, t in left:
                    if merged and len(t) == 1 and x - merged[-1][2] < 14:
                        merged[-1] = (merged[-1][0], f"{merged[-1][1]}.{t}", x)
                    else:
                        merged.append((x, t, x))
                block = {"type": order[len({r["type"] for r in rows}) if block is None or block.get("rows") else order.index(block["type"])],
                         "dd": [(x, float(t)) for x, t, _ in merged], "rows": 0}
                if block["dd"][0][1] != first_dd[block["type"]]:
                    issues.append(f"p{page}: block starting at dd {block['dd'][0][1]} is not {block['type']}")
                continue
            if block is None or not left or "." in left[0][1] or float(left[0][1]) < 100 or left[0][0] > 90:
                continue
            n1 = float(left[0][1])
            block["rows"] += 1
            last_dd = block["dd"][-1][0]
            for x, t in left[1:]:
                if x > last_dd + 12:
                    break  # the ratio increments dP1 to the right (merged cells, not read)
                if t == "—":
                    continue
                cx = x + 4
                dd = min(block["dd"], key=lambda d: abs(d[0] - cx))
                if abs(dd[0] - cx) > 11:
                    issues.append(f"p{page} {block['type']} n1 {n1:g}: {t} not under a dd1 column")
                    continue
                rows.append({"designation": f"{block['type']}-{dd[1]:g}-{n1:g}", "type": block["type"], "dd1": dd[1], "n1": n1, "P1": float(t)})
    for page, t in _ocr_tables(["14-1-19"]):
        cols = t["columns"]
        speeds = [(c, float(c.split("=")[1])) for c in cols if c.startswith("n1=")]
        by_key: dict[tuple, dict] = {}
        for raw in t["rows"]:
            c = dict(zip(cols, raw))
            for name, n1 in speeds:
                v = num(c[name].rstrip("①").strip()) if c[name] not in ("", "—") else None
                if v is None:
                    continue
                key = (c["型号"], float(c["dd1"]), n1)
                r = by_key.setdefault(key, {"designation": f"{key[0]}-{key[1]:g}-{n1:g}", "type": key[0], "dd1": key[1], "n1": n1})
                r[{"1": "P1", "1.5": "P1_i1_5", "≥3": "P1_i3"}[c["i"]]] = v
        rows += [r for r in by_key.values() if "P1" in r]
    seen = set()
    for r in rows:
        if r["designation"] in seen:
            issues.append(f"duplicate {r['designation']}")
        seen.add(r["designation"])
    for typ in set(r["type"] for r in rows):
        for dd in set(r["dd1"] for r in rows if r["type"] == typ):
            rs = sorted((r for r in rows if r["type"] == typ and r["dd1"] == dd), key=lambda r: r["n1"])
            for a, r, b in zip(rs, rs[1:], rs[2:]):
                if r["P1"] < a["P1"] and b["P1"] > a["P1"]:  # a dip between two higher speeds: likely a misprint
                    r["status"] = "unverified"
                    r["note"] = f"printed {r['P1']:g} kW is below both neighbours ({a['P1']:g} at {a['n1']:g}, {b['P1']:g} at {b['n1']:g} r/min)"
    return rows, issues


SPECS += [
    {
        "id": "V-belt wrap factor", "year": None, "iso": None, "key": "designation", "vol": 3, "pages": [827],
        "description_zh": "V 带包角修正系数 Kα（表 14-1-21），小带轮包角 180°～90°，每 5° 一档。",
        "description_en": "Wrap angle factor Ka of V-belts (table 14-1-21), small pulley wrap 180 to 90 deg in 5 deg steps.",
        "title": "V-belts - Wrap angle factor", "title_zh": "V 带包角修正系数", "family": "v_belt", "table": "包角修正系数 Kα（表 14-1-21）",
        "columns": {"designation": "wrap angle", "alpha_deg": "small pulley wrap angle, deg", "Ka": "wrap angle factor"},
        "extract": v_belt_wrap_factor,
    },
    {
        "id": "V-belt ratings", "year": None, "iso": None, "key": "designation", "vol": 3, "pages": [816, 817, 818, 819, 820, 821, 822, 823],
        "classical_pages": [816, 817, 818, 819],
        "description_zh": "单根 V 带的基本额定功率 P1（kW）：普通 V 带（Y～E，表 14-1-18，i = 1）和基准宽度制窄 V 带（SPZ～SPC，表 14-1-19，另给 i = 1.5 和 i ≥ 3 的值），按带型、小带轮基准直径 dd1 和转速 n1 查。普通 V 带的传动比功率增量 ΔP1 未收录，按 i = 1 计算偏于保守。窄 V 带部分来自乱码页的视觉转录。",
        "description_en": "Basic power rating P1 (kW) of one V-belt: classical Y to E (table 14-1-18, i = 1) and narrow SPZ to SPC (table 14-1-19, also i = 1.5 and i >= 3), by type, small datum diameter dd1 and speed n1. The classical ratio increments dP1 are not included: rating at i = 1 is conservative. The narrow part comes from the vision transcription of garbled pages.",
        "title": "V-belts - Basic power ratings", "title_zh": "V 带额定功率", "family": "v_belt",
        "table": "普通 V 带额定功率（表 14-1-18）、基准宽度制窄 V 带额定功率（表 14-1-19）",
        "columns": {"designation": "<type>-<dd1>-<n1>", "type": "belt type", "dd1": "small datum diameter, mm", "n1": "small pulley speed, r/min",
                    "P1": "rating at i = 1, kW", "P1_i1_5": "rating at i = 1.5 (narrow only), kW", "P1_i3": "rating at i >= 3 (narrow only), kW",
                    "note": "why a row is unverified"},
        "extract": v_belt_ratings,
    },
]


def jaw_couplings(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 5272 LM jaw couplings (table 7-2-49), printed sideways: one column group per size, one
    column per bore group inside it. Rows are found by their printed labels; rows split by type
    (LM, LMD, LMS) follow their label row, and the LM row is the one used."""
    rows, issues = [], []
    for page in spec["pages"]:
        g = grid(pdf_dir, spec["vol"], page)
        label = lambda r: (" ".join(r[0]).strip(), " ".join(r[1]).strip(), " ".join(r[2]).strip())  # noqa: E731

        def find(first: str, second: str | None = None) -> list:
            for k, r in enumerate(g):
                a, b, _ = label(r)
                if a == first and (second is None or b == second):
                    return r
            raise ValueError(f"p{page}: no row {first!r} {second!r}")

        def lm_of(first: str) -> list:  # the LM row of a label split by type (LMS printed first)
            k = next(k for k, r in enumerate(g) if label(r)[0] == first)
            return next(r for r in g[k:] if label(r)[1] == "LM")

        sizes, bores = find("型 号"), next(r for r in g if label(r)[0].startswith("轴孔直径"))
        ly = next(r for r in g if label(r)[1] == "Y型")
        lj = next(r for r in g if label(r)[1].startswith("J"))
        ta = next(r for r in g if label(r)[2] == "a/HA")
        tb = next(r for r in g if label(r)[2] == "b/HD")
        speed_k = next(k for k, r in enumerate(g) if label(r)[0].startswith("许用转速"))
        size_cols = [j for j in range(4, len(sizes)) if sizes[j]]
        for n, j0 in enumerate(size_cols):
            j1 = size_cols[n + 1] if n + 1 < len(size_cols) else len(sizes)
            v = lambda r, j=j0: num(" ".join(r[j])) if j < len(r) and r[j] else None  # noqa: E731
            size = " ".join(sizes[j0]).split()[0]  # the cell names LM, LMD and LMS of one size
            base = {"size": size, "T_Nm": v(ta), "T_b_Nm": v(tb), "n_max_rpm": v(g[speed_k + 1]), "n_max_lmd_rpm": v(g[speed_k]),
                    "L_rec": v(next(r for r in g if label(r)[1] == "L 推荐")), "D": v(find("D")), "D1": v(find("D 1")),
                    "L0": v(lm_of("L 0")), "mass_kg": v(lm_of("质 量")), "inertia_kgm2": v(lm_of("转动惯量"))}
            for j in range(j0, j1):
                for t in " ".join(bores[j]).split(","):
                    d = num(t.replace("∗", "").strip())
                    if d is not None:
                        rows.append({"designation": f"{size}-{d:g}", **base, "d": d, "L_Y": v(ly, j), "L_J1": v(lj, j), "star": "∗" in t,
                                     "gap": round(base["L0"] - 2 * base["L_rec"], 3)})
    for r in rows:
        if not (r["d"] < r["D"] and r["L_J1"] < r["L_Y"] and r["gap"] > 0 and r["D"] < r["D1"]):
            r["status"] = "unverified"
            issues.append(f"{r['designation']}: d < D < D1, J1 < Y and a positive gap L0 - 2 L do not hold")
    sizes = list(dict.fromkeys(r["size"] for r in rows))
    first = {s: next(r for r in rows if r["size"] == s) for s in sizes}
    for a, b in zip(sizes, sizes[1:]):
        if first[b]["T_Nm"] <= first[a]["T_Nm"]:
            issues.append(f"torque does not grow from {a} to {b}")
    for a, b, c in zip(sizes, sizes[1:], sizes[2:]):
        if first[b]["n_max_rpm"] < first[c]["n_max_rpm"]:  # speed falls with size: a dip is a misprint (LM2 prints 1200 for 12000)
            for r in rows:
                if r["size"] == b:
                    r["note"] = f"printed LM speed {first[b]['n_max_rpm']:g} r/min is below the larger {c} ({first[c]['n_max_rpm']:g}); likely a misprint"
    return rows, issues


SPECS += [
    {
        "id": "GB/T 5272", "year": 2002, "iso": None,
        "description_zh": "梅花形弹性联轴器（LM 基本型，LMD 单法兰、LMS 双法兰同规格）：按型号和轴孔直径给出公称转矩（弹性件 a 硬度 80HA、b 硬度 90HD）、许用转速、Y 型和 J1/Z 型轴孔长度、推荐轴孔长度、总长 L0、外径 D、法兰径 D1、质量和转动惯量。带“∗”的轴孔直径见手册注。用于电机与丝杠、泵等之间的减振连接。",
        "description_en": "Jaw (spider) couplings, type LM (LMD and LMS share the sizes): nominal torque for elements of hardness a (80 HA) and b (90 HD), allowed speed, Y and J1/Z hole lengths, recommended hole length, overall length L0, outside diameter D, flange diameter D1, mass and inertia, by size and bore. Bores marked with an asterisk follow the handbook's note. Used for damped joints between motors and lead screws or pumps.",
        "title": "Jaw couplings with spider", "title_zh": "梅花形弹性联轴器",
        "family": "jaw_coupling", "key": "designation", "vol": 2, "pages": [528, 529],
        "table": "LM 型—基本型、LMD 型—单法兰型、LMS 型—双法兰型联轴器（表 7-2-49，摘自 GB/T 5272—2002）",
        "columns": {"designation": "<size>-<bore>, e.g. LM3-24", "size": "LM1..LM14", "d": "shaft bore, mm", "star": "bore marked with an asterisk",
                    "T_Nm": "nominal torque, element a (80 HA), N·m", "T_b_Nm": "nominal torque, element b (90 HD), N·m",
                    "n_max_rpm": "allowed speed, LM, r/min", "n_max_lmd_rpm": "allowed speed, LMD/LMS, r/min", "L_Y": "Y type hole length, mm",
                    "L_J1": "J1/Z type hole length, mm", "L_rec": "recommended hole length, mm", "L0": "overall length of LM at L_rec, mm",
                    "gap": "spider gap L0 - 2 L_rec, mm", "D": "outside diameter, mm", "D1": "flange diameter (LMD, LMS), mm",
                    "mass_kg": "mass of LM, kg", "inertia_kgm2": "inertia of LM, kg·m²", "note": "remark on a printed value"},
        "extract": jaw_couplings,
    },
]


def reamed_bolts(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 27/28 hexagon head reamed bolts (table 6-1-89): shank ds (h9), head s and k, length range
    per size and the length series printed under the table; pitch from GB/T 196 (coarse)."""
    import json

    from extract import page_text

    rows_t = _inventory_rows("6-1-89")
    sizes = [_cell(rows_t[0], j).strip("()") for j in range(2, len(rows_t[0]))]
    ds_max = [num(_cell(rows_t[1], j)) for j in range(2, len(rows_t[1]))]
    ds_min = [num(_cell(rows_t[2], j)) for j in range(2, len(rows_t[2]))]
    stacked = [_cell(rows_t[3], j).split() for j in range(2, len(rows_t[3]))]
    lsizes = [_cell(rows_t[4], j).strip("()") for j in range(1, len(rows_t[4]))]
    lcells = {lsizes[k]: _cell(rows_t[5], k + 1) for k in range(len(lsizes)) if lsizes[k]}
    text = page_text(pdf_dir, spec["vol"], 118)
    series = [v for v in (num(x.strip("() \n")) for x in re.split(r"[,，]", text[text.index("l系列") + 3: text.index("技术条件")])) if v]
    coarse = {r["designation"]: r["pitch"] for r in json.loads((INVENTORY.parent / "library" / "L1" / "gb-t-196.json").read_text())["rows"] if r.get("coarse")}
    rows, issues = [], []
    for size, dmax, dmin, st in zip(sizes, ds_max, ds_min, stacked):
        if len(st) != 7:
            issues.append(f"{size}: expected s k r e dp l2 d1, got {st}")
            continue
        s, k, r, e, dp, l2, d1 = (num(x) for x in st)
        m = re.match(r"(\d+)~\s*(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)", lcells.get(size, ""))
        if not m:
            issues.append(f"{size}: no length range")
            continue
        lmin, lmax = float(m.group(1)), float(m.group(2))
        d = float(size[1:])
        row = {"designation": size, "d": d, "pitch": coarse.get(size), "ds_max": dmax, "ds_min": dmin, "s": s, "k": k, "r_min": r, "e_min": e,
               "dp": dp, "l2": l2, "d1_min": d1, "lengths": [l for l in series if lmin <= l <= lmax], "m": float(m.group(3)), "n": float(m.group(4))}
        if not (d < dmax and dmin < dmax and s > dmax and row["pitch"] and row["lengths"]):
            row["status"] = "unverified"
            issues.append(f"{size}: d < ds, s > ds, coarse pitch and lengths do not hold")
        rows.append(row)
    return rows, issues


SPECS += [
    {
        "id": "GB/T 27", "year": 2013, "iso": None,
        "description_zh": "六角头加强杆螺栓（铰制孔用螺栓，GB/T 27；带开口销孔的 GB/T 28 同尺寸）：按螺纹规格给出无螺纹杆径 ds（h9）、对边 s、头高 k、对角 e、长度范围和长度系列。螺栓杆与铰制孔配合传递横向载荷，用于凸缘联轴器等。",
        "description_en": "Hexagon head reamed (fitted) bolts, GB/T 27 (GB/T 28 with a split pin hole shares the sizes): shank diameter ds (h9), width across flats s, head height k, width across corners e, length range and length series by thread size. The shank fits a reamed hole and carries shear, as in flange couplings.",
        "title": "Hexagon head bolts for reamed holes", "title_zh": "六角头加强杆螺栓",
        "family": "reamed_bolt", "key": "designation", "vol": 2, "pages": [117, 118], "table": "六角头螺杆带孔加强杆螺栓（表 6-1-89，摘自 GB/T 27、GB/T 28—2013）",
        "columns": {"designation": "thread size", "d": "thread diameter, mm", "pitch": "coarse pitch (GB/T 196), mm", "ds_max": "shank diameter max (h9), mm",
                    "ds_min": "shank diameter min, mm", "s": "width across flats, mm", "k": "head height, mm", "r_min": "fillet min, mm",
                    "e_min": "width across corners min, mm", "dp": "point diameter, mm", "l2": "thread end length, mm", "d1_min": "split pin hole min (GB/T 28), mm",
                    "lengths": "nominal lengths of the series within the range, mm", "m": "split pin hole position (GB/T 28), mm", "n": "(GB/T 28), mm"},
        "extract": reamed_bolts,
    },
]


# GB/T 7810 housed insert bearings: the units the system models, by housing type (table, housing column
# names as printed). UCFU/UCFLU are the handbook's names for UCF/UCFL.
_UNIT_TABLES = {"8-2-109": "P", "8-2-111": "FU", "8-2-118": "FLU"}
_UNIT_TEXT = {"ds", "eccentric_collar", "偏心套代号"}


def housed_units(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 7810 pillow block (UCP/UELP), square flange (UCFU/UELFU) and rhombus flange (UCFLU/UELFLU)
    units from the vision transcriptions: one row per unit, with its insert bearing (UC/UEL, GB/T 3882),
    housing number and housing dimensions as printed."""
    rows, issues, seen = [], [], set()
    for page, t in _ocr_tables(list(_UNIT_TABLES)):
        cols = t["columns"]
        unit_col = next(c for c in cols if c.startswith("UC"))
        brg_col = next(c for c in cols if c != unit_col and c.startswith("UC"))
        housing_col = cols[-1]
        for raw in t["rows"]:
            cell = dict(zip(cols, raw))
            unit = re.sub(r"\s+", " ", cell[unit_col]).strip()
            if unit in seen:
                continue
            seen.add(unit)
            kind = unit.split()[0]
            r = {"designation": unit, "type": kind, "bearing": re.sub(r"\s+", " ", cell[brg_col]).strip(),
                 "housing": re.sub(r"\s+", " ", cell[housing_col]).strip()}
            for c in cols:
                if c in (unit_col, brg_col, housing_col):
                    continue
                name = {"偏心套代号": "eccentric_collar", "ds": "set_screw"}.get(c, _RENAME.get(c, c))
                v = cell[c]
                r[name] = None if v in ("", "—") else (v.replace("×", "x") if c in _UNIT_TEXT else num(v))
            if r.get("C") is None and r.get("C_max") is not None:
                r["C"] = r["C_max"]  # from size 216 up the table prints the outer ring width as min / max
            problems = []
            d, D, B = r.get("d"), r.get("D"), r.get("B")
            code = re.search(r"(\d)(\d\d)$", unit)
            if not (d and D and B and d < D and r.get("C") and r["C"] < D):
                problems.append("d < D and C < D do not hold")
            if not code or d != {0: 10.0, 1: 12.0, 2: 15.0, 3: 17.0}.get(int(code.group(2)), 5.0 * int(code.group(2))):
                problems.append(f"bore {d} does not match {unit}")
            if kind in ("UCP", "UELP") and not (r.get("H") and r.get("J") and r.get("L_max") and r["J"] < r["L_max"] and r["H"] > D / 2):
                problems.append("J < L and H > D/2 do not hold")
            if kind in ("UCFU", "UELFU", "UCFLU", "UELFLU") and not (r.get("J") and r.get("L_max") and r["J"] < (r.get("H_max") or r["L_max"] * 1.5)):
                problems.append("bolt spacing J does not fit the flange")
            if problems:
                r["status"] = "unverified"
                issues.append(f"p{page} {unit}: " + "; ".join(problems))
            rows.append(r)
    return rows, issues


def plummer_blocks(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 7813 SN plummer block housings for adapter-sleeve bearings (table 8-2-126): one row per
    housing with the bearings it takes, as printed."""
    rows, issues = [], []
    for page, t in _ocr_tables(["8-2-126"]):
        cols = t["columns"]
        brg_cols = [c for c in cols if c.startswith("调心")]
        for raw in t["rows"]:
            cell = dict(zip(cols, raw))
            r = {"designation": re.sub(r"\s+", " ", cell["SN 型"]).strip()}
            for c in cols:
                if c == "SN 型" or c in brg_cols:
                    continue
                v = cell[c]
                r[_RENAME.get(c, c)] = None if v in ("", "—") else (v if c == "S" else num(v))
            r["bearings"] = [re.sub(r"\s+", " ", cell[c]).strip() for c in brg_cols if cell[c] not in ("", "—")]
            problems = []
            if not (r.get("d1") and r.get("d") and r.get("D") and r["d1"] < r["d"] < r["D"]):
                problems.append("d1 < d < D does not hold")
            if not (r.get("H") and r.get("J") and r.get("L_max") and r["J"] < r["L_max"] and r["H"] > r["D"] / 2):
                problems.append("J < L and H > D/2 do not hold")
            if not re.fullmatch(r"M\d+", r.get("S") or ""):
                problems.append(f"bolt thread {r.get('S')}")
            if problems:
                r["status"] = "unverified"
                issues.append(f"p{page} {r['designation']}: " + "; ".join(problems))
            rows.append(r)
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 7810", "year": 1995, "iso": None,
     "description_zh": "带座外球面球轴承（GB/T 7810）：铸造立式座 UCP/UELP、方形座 UCFU/UELFU、菱形座 UCFLU/UELFLU 三种带座轴承，按带座轴承代号给出所配外球面球轴承（UC 顶丝型 / UEL 偏心套型）的 d、D、B、C、S、额定载荷，以及座的中心高、总长、地脚螺栓孔距 J、螺栓孔 N 等安装尺寸。用于输送、农机等轻载轴系的整体轴承座选型和建模。",
     "description_en": "Housed insert ball bearing units (GB/T 7810): cast pillow blocks UCP/UELP, square flanges UCFU/UELFU and rhombus flanges UCFLU/UELFLU. By unit designation: the insert bearing (UC with set screws, UEL with an eccentric collar) d, D, B, C, S and load ratings, and the housing's centre height, length, bolt spacing J, bolt hole N and other mounting dimensions. Used to select and model one-piece bearing units for light shafts such as conveyors.",
     "title": "Rolling bearings - Insert bearing units with cast housings", "title_zh": "带座外球面球轴承",
     "family": "bearing_unit", "pages": list(range(1260, 1264)) + list(range(1266, 1270)) + list(range(1282, 1285)),
     "table": "带立式座、方形座、菱形座外球面球轴承（表 8-2-109、8-2-111、8-2-118，摘自 GB/T 7810—1995）",
     "columns": {"designation": "unit designation, e.g. UCP 205", "type": "UCP, UELP, UCFU, UELFU, UCFLU or UELFLU",
                 "bearing": "insert bearing, UC (set screws) or UEL (eccentric collar)", "housing": "housing number (P, FU, FLU)",
                 "d": "bore, mm", "D": "outside diameter, mm", "B": "inner ring width, mm", "S": "inner ring offset to the outer ring centre, mm",
                 "C": "outer ring width, mm (the max where min / max are printed)", "C_min": "outer ring width min (216 and up), mm",
                 "C_max": "outer ring width max (216 and up), mm", "set_screw": "set screw thread (UC)", "G": "set screw position, mm", "d1_max": "eccentric collar diameter (UEL), mm",
                 "Cr_kN": "basic dynamic radial load rating, kN", "C0r_kN": "basic static radial load rating, kN", "eccentric_collar": "eccentric collar (UEL)",
                 "A_max": "housing width, mm", "H": "centre height (pillow block), mm", "H1_max": "base thickness (pillow block), mm",
                 "N_min": "bolt hole width, mm", "N_max": "bolt hole length (slot), mm", "N1_min": "slot length at the base (pillow block), mm",
                 "J": "bolt spacing, mm", "L_max": "overall length (pillow block) or flange side (square, rhombus width), mm",
                 "A1_max": "flange thickness (flanges), mm", "A2": "mounting face to bearing centre (flanges), mm", "H_max": "rhombus flange length, mm"},
     "extract": housed_units},
    {**_OCR, "id": "GB/T 7813", "year": 2008, "iso": "ISO 113",
     "description_zh": "SN 型剖分立式轴承座（GB/T 7813，适用带紧定套的调心球/调心滚子轴承）：按座型号给出轴径 d1、轴承内径 d、外径 D、座宽 g、中心高 H、底座厚 H1、总长 L、地脚螺栓孔距 J、螺栓规格 S、孔尺寸 N/N1 和所配轴承代号。用于重载轴系（风机、输送机滚筒）的轴承座选型和建模。",
     "description_en": "SN split plummer block housings (GB/T 7813) for self-aligning ball and spherical roller bearings on adapter sleeves: shaft d1, bearing bore d and outside diameter D, seat width g, centre height H, base thickness H1, length L, bolt spacing J, bolt thread S, bolt hole N/N1 and the bearings each housing takes, by housing designation. Used for heavy shafts such as fans and conveyor pulleys.",
     "title": "Rolling bearings - Plummer block housings, SN series", "title_zh": "滚动轴承 SN 型剖分立式轴承座",
     "family": "plummer_block", "pages": [1296, 1297], "table": "适用带紧定套轴承的等径孔滚动轴承座（表 8-2-126，摘自 GB/T 7813—2008）",
     "columns": {"designation": "housing designation, e.g. SN 507", "d1": "shaft diameter (adapter sleeve), mm", "d": "bearing bore, mm",
                 "D": "bearing outside diameter = housing seat, mm", "g": "seat width, mm", "A_max": "housing width, mm", "A1": "base width, mm",
                 "H": "centre height, mm", "H1_max": "base thickness, mm", "L_max": "overall length, mm", "J": "bolt spacing, mm", "S": "bolt thread",
                 "N1": "bolt hole width, mm", "N": "bolt hole length (slot), mm", "mass_kg": "mass, kg",
                 "bearings": "bearings it takes as printed (12/13, 22/23 self-aligning ball; 222, 223 spherical roller), with adapter sleeves"},
     "extract": plummer_blocks},
]


def _merged(rows: list[list[str]]) -> list[list[str]]:
    """Fill the cells of vertically merged bands: the ruled grid prints a band's value in its first row."""
    out, last = [], None
    for r in rows:
        r = [c if c else (last[i] if last and i < len(last) else "") for i, c in enumerate(r)]
        out.append(r)
        last = r
    return out


_BEARING_ONLY_NUTS = {"M25x1.5", "M35x1.5", "M40x1.5", "M50x1.5", "M55x2", "M65x2", "M75x2"}


def round_nuts(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 812 slotted round nuts (table 6-1-154): dk, d1, m, slot h and t, chamfers C and C1 by thread.
    The sizes footnoted (1) mainly serve rolling bearing locking (the ruled grid drops the marks; the
    page image lists M25, M35, M40, M50, M55, M65 and M75)."""
    rows_t = [[_cell(r, i) for i in range(9)] for r in _inventory_rows("6-1-154")[1:]]
    rows_t = _merged([r for r in rows_t if r[0].startswith("M")])
    rows, issues = [], []
    for r in rows_t:
        m = re.fullmatch(r"M(\d+)×(\d+(?:\.\d+)?)", r[0])
        size = f"M{m.group(1)}x{m.group(2)}"
        d, pitch = float(m.group(1)), float(m.group(2))
        dk, d1, mm, h, t, c, c1, mass = (num(x) for x in r[1:])
        row = {"designation": size, "d": d, "pitch": pitch, "dk": dk, "d1": d1, "m": mm, "h_min": h, "t_min": t, "C": c, "C1": c1,
               "mass_kg_per_1000": mass, "slots": 4 if d <= 100 else 6, "bearing_locking": size in _BEARING_ONLY_NUTS}
        if not (d < d1 < dk and h < dk - d1 and t < (dk - d) / 2 and mm and mass):
            row["status"] = "unverified"
            issues.append(f"{size}: d < d1 < dk and slot within the wall do not hold")
        rows.append(row)
    if len(rows) != 48:
        issues.append(f"expected 48 sizes, got {len(rows)}")
    return rows, issues


def tab_washers(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 858 tab washers for round nuts (table 6-1-172, printed in two halves): d, D, D1, S, b, a, h
    and the shaft end slot b1 x t; '—' in t marks the bearing-locking-only sizes."""
    raw = [[_cell(r, i) for i in range(22)] for r in _inventory_rows("6-1-172")[2:]]
    halves = [_merged([r[:11] for r in raw]), _merged([r[11:] for r in raw])]
    rows, issues = [], []
    for half in halves:
        for r in half:
            size = num(r[0])
            d, D, D1, s, b, a, h, mass, b1 = (num(x) for x in r[1:10])
            t = None if r[10] in ("—", "-") else num(r[10])
            row = {"designation": f"{size:g}", "thread_d": size, "d": d, "D": D, "D1": D1, "S": s, "b": b, "a": a, "h": h,
                   "mass_kg_per_1000": mass, "b1": b1, "t": t, "bearing_locking_only": t is None}
            if not (size < d < D1 < D and a < d and b1 > b and (t is None or t < size)):
                row["status"] = "unverified"
                issues.append(f"{size:g}: thread < d < D1 < D, a < d, b1 > b, t < thread do not hold")
            rows.append(row)
    if len(rows) != 48:
        issues.append(f"expected 48 sizes, got {len(rows)}")
    return rows, issues


SPECS += [
    {
        "id": "GB/T 812", "year": 1988, "iso": None,
        "description_zh": "圆螺母（GB/T 812，细牙，4 槽或 6 槽）：按螺纹规格给出外径 dk、端面凸台径 d1、厚度 m、槽宽 h、槽深 t 和倒角 C/C1。注①的规格（M25、M35、M40 等）多用于滚动轴承锁紧。用于轴端锁紧滚动轴承内圈，与 GB/T 858 止动垫圈配用。",
        "description_en": "Slotted round nuts (GB/T 812, fine thread, 4 or 6 slots): outside diameter dk, face diameter d1, thickness m, slot width h, slot depth t and chamfers C/C1 by thread. The footnoted sizes (M25, M35, M40 ...) mainly serve rolling bearing locking. Used to lock a bearing inner ring on a shaft end, with a GB/T 858 tab washer.",
        "title": "Slotted round nuts", "title_zh": "圆螺母",
        "family": "round_nut", "key": "designation", "vol": 2, "pages": [172], "table": "圆螺母（表 6-1-154，摘自 GB/T 812—1988）",
        "columns": {"designation": "thread, e.g. M40x1.5", "d": "thread diameter, mm", "pitch": "fine pitch, mm", "dk": "outside diameter, mm",
                    "d1": "face (boss) diameter, mm", "m": "thickness, mm", "h_min": "slot width min, mm", "t_min": "slot depth min, mm",
                    "C": "outer chamfer, mm", "C1": "bore chamfer, mm", "mass_kg_per_1000": "mass per 1000, kg", "slots": "4 up to M100x2, 6 from M105x2",
                    "bearing_locking": "footnoted size, mainly for rolling bearing locking"},
        "extract": round_nuts,
    },
    {
        "id": "GB/T 858", "year": 1988, "iso": None,
        "description_zh": "圆螺母用止动垫圈（GB/T 858）：按规格（螺纹大径）给出内径 d、外径 D（参考）、齿外径 D1、厚度 S、外齿宽 b、内舌至外侧距离 a、内舌高 h，以及轴端槽宽 b1 和槽深定位 t。t 为“—”的规格仅用于滚动轴承锁紧。用于与 GB/T 812 圆螺母配合防松。",
        "description_en": "Tab washers for slotted round nuts (GB/T 858): bore d, outside diameter D (reference), tab circle D1, thickness S, outer tab width b, inner tab position a and height h, and the shaft end slot width b1 and depth t, by size (thread diameter). Sizes with t printed as a dash serve rolling bearing locking only. Locks a GB/T 812 round nut.",
        "title": "Tab washers for slotted round nuts", "title_zh": "圆螺母用止动垫圈",
        "family": "tab_washer", "key": "designation", "vol": 2, "pages": [186], "table": "圆螺母用止动垫圈（表 6-1-172，摘自 GB/T 858—1988）",
        "columns": {"designation": "size (thread diameter), e.g. 40", "thread_d": "thread diameter, mm", "d": "bore, mm", "D": "outside diameter (reference), mm",
                    "D1": "tab circle diameter, mm", "S": "thickness, mm", "b": "outer tab width, mm", "a": "inner tab: bore side to tab tip, mm",
                    "h": "inner tab height, mm", "mass_kg_per_1000": "mass per 1000, kg", "b1": "shaft end slot width, mm",
                    "t": "shaft end slot: thread side to slot bottom, mm (none for bearing-locking-only sizes)", "bearing_locking_only": "t printed as a dash"},
        "extract": tab_washers,
    },
]


def _txt(v: str):
    return None if v in ("", "—", "-") else num(v.strip("()"))


def plain_housings(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 2560 HZ solid plummer blocks with a bush (table 8-1-9) from the vision transcription."""
    rows, issues = [], []
    for page, t in _ocr_tables(["8-1-9"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            r = {"designation": c["型号"], **{k: _txt(c[k]) for k in ("d", "D", "R", "B", "b", "L", "L1", "H", "h", "H1", "d1", "C")},
                 "oil_cup_thread": c["d2"].replace("×", "x"), "mass_kg": _txt(c["W"])}
            if not (r["d"] < r["D"] and r["L1"] < r["L"] and r["h"] < r["H"] and r["designation"] == f"HZ{int(r['d']):03d}"):
                r["status"] = "unverified"
                issues.append(f"p{page} {r['designation']}: d < D, L1 < L, h < H do not hold")
            rows.append(r)
    return rows, issues


def solid_bushes(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/ZQ 4613 solid copper alloy bushes (table 8-1-20): A plain, B with oil hole and groove (fits the
    JB/T 2560 housings), C flanged; lengths B1..B3 (A, C) and B4 (B)."""
    rows, issues = [], []
    for page, t in _ocr_tables(["8-1-20"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            d = _txt(c["d"])
            r = {"designation": f"{d:g}", "d": d, "avoid": c["d"].startswith("("), "D": _txt(c["D"]), "D1": _txt(c["D1"]),
                 "lengths": [x for x in (_txt(c[f"B_{k}"]) for k in (1, 2, 3)) if x], "B_oil": _txt(c["B_4"]),
                 "oil_hole_d1": _txt(c["d1"]), "flange_l1": _txt(c["l1"]), "flange_l2": _txt(c["l2(h12)"]), "groove_t": _txt(c["t"]),
                 "groove_b": _txt(c["b"]), "C": _txt(c["C"]), "C1": _txt(c["C1"])}
            if not (d < r["D"] < r["D1"] and r["lengths"] == sorted(r["lengths"])):
                r["status"] = "unverified"
                issues.append(f"p{page} {c['d']}: d < D < D1 and rising lengths do not hold")
            rows.append(r)
    return rows, issues


def spherical_plain(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Lubricated radial spherical plain bearings GE..E/ES, GEG, GEEW/GEEM (table 8-1-61, three pages):
    one row per designation, the -2RS sealed one sharing the open one's dimensions."""
    rows, issues, seen = [], [], set()
    for page, t in _ocr_tables(["8-1-61"]):
        cols = t["columns"]
        for raw in t["rows"]:
            c = dict(zip(cols, raw))
            base = {_RENAME.get(k, k): _txt(c[k]) for k in cols if k not in ("型号", "型号_2RS", "系列")}
            base["alpha_deg"] = base.pop("α")
            for k in ("型号", "型号_2RS"):
                code = re.sub(r"\s+", "", c.get(k) or "")
                if not code or code in seen:
                    continue
                seen.add(code)
                r = {"designation": code, "sealed": code.endswith("-2RS"), **base}
                if not (r["d"] < r["dk"] < r["D"] and r["C"] < r["B"]):
                    r["status"] = "unverified"
                    issues.append(f"p{page} {code}: d < dk < D and C < B do not hold")
                rows.append(r)
    return rows, issues


SPECS += [
    {**_OCR, "id": "JB/T 2560", "year": 2007, "iso": None,
     "description_zh": "整体有衬正滑动轴承座（JB/T 2560，HZ 系列）：按轴承内径给出轴套外径 D、座宽 B、底座宽 b、总长 L、地脚螺栓孔距 L1、中心高 h、高 H、底座厚 H1、螺栓孔 d1、油杯螺纹 d2 和倒角 C。配 JB/ZQ 4613 B 型轴套。用于低速、轻载轴的整体滑动轴承支承建模。",
     "description_en": "Solid plummer blocks for plain bearings with a bush (JB/T 2560, HZ series): bush outside diameter D, width B, base width b, length L, bolt spacing L1, centre height h, height H, base thickness H1, bolt hole d1, oil cup thread d2 and chamfer C by bore. Takes a JB/ZQ 4613 type B bush. Used to model solid plain bearing supports of slow, lightly loaded shafts.",
     "title": "Solid plummer blocks for plain bearings with bush", "title_zh": "整体有衬正滑动轴承座",
     "family": "plain_bearing", "pages": [849], "table": "整体有衬正滑动轴承（表 8-1-9，摘自 JB/T 2560—2007）",
     "columns": {"designation": "HZ + bore", "d": "bore (H8), mm", "D": "bush outside diameter = housing bore, mm", "R": "boss radius, mm", "B": "housing width, mm",
                 "b": "base width, mm", "L": "length, mm", "L1": "bolt spacing, mm", "H": "height, mm", "h": "centre height (h12), mm", "H1": "base thickness, mm",
                 "d1": "bolt hole, mm", "oil_cup_thread": "oil cup thread d2", "C": "chamfer, mm", "mass_kg": "mass, kg"},
     "extract": plain_housings},
    {**_OCR, "id": "JB/ZQ 4613", "year": 2006, "iso": None,
     "description_zh": "整体轴套（JB/ZQ 4613，ZCuAl10Fe3）：按内径给出外径 D、法兰径 D1、A/C 型长度 B1~B3、B 型（带油孔油槽，配 JB/T 2560 轴承座）长度 B4、油孔 d1、法兰 l1/l2、油槽 t/b 和倒角。括号内尺寸尽量不选用。用于滑动轴承轴套选型和建模。",
     "description_en": "Solid bushes (JB/ZQ 4613, ZCuAl10Fe3): outside diameter D, flange diameter D1, lengths B1..B3 of types A and C, length B4 of type B (oil hole and groove, fits JB/T 2560 housings), oil hole d1, flange l1/l2, groove t/b and chamfers by bore. Sizes in brackets are to be avoided. Used to select and model plain bearing bushes.",
     "title": "Solid bushes", "title_zh": "整体轴套", "family": "plain_bearing", "pages": [859],
     "table": "整体轴套尺寸（表 8-1-20，摘自 JB/ZQ 4613—2006）",
     "columns": {"designation": "bore d", "d": "bore, mm", "avoid": "printed in brackets (avoid)", "D": "outside diameter, mm", "D1": "flange diameter (C), mm",
                 "lengths": "lengths B1..B3 (A, C), mm", "B_oil": "length B4 (B, with oil hole), mm", "oil_hole_d1": "oil hole (B), mm", "flange_l1": "flange l1 (C), mm",
                 "flange_l2": "flange thickness l2 (C, h12), mm", "groove_t": "oil groove depth, mm", "groove_b": "oil groove width (B), mm", "C": "chamfer, mm", "C1": "chamfer C1 (B), mm"},
     "extract": solid_bushes},
    {**_OCR, "id": "GB/T 9163", "year": 2001, "iso": None,
     "description_zh": "润滑型向心关节轴承（GB/T 9163，GE…E/ES 正常系列、GEG 加宽系列、GEEW/GEEM 系列，-2RS 带密封）：按型号给出 d、D、内圈宽 B、外圈宽 C、球径 dk、d1、倒角、额定动/静载荷、倾斜角 α、质量和安装尺寸。手册 3.10.5 节注明 GB/T 9161~9164—2001 规定关节轴承外形尺寸。用于连杆、液压缸耳环等摆动支点。",
     "description_en": "Lubricated radial spherical plain bearings (GB/T 9163: GE..E/ES normal series, GEG wide series, GEEW/GEEM, -2RS sealed): d, D, inner ring width B, outer ring width C, sphere diameter dk, d1, chamfers, dynamic and static ratings, tilt angle alpha, mass and mounting dimensions by designation. The handbook's section 3.10.5 cites GB/T 9161..9164-2001 for spherical plain bearing dimensions. Used for oscillating pivots such as links and cylinder eyes.",
     "title": "Spherical plain bearings - Radial", "title_zh": "向心关节轴承", "family": "spherical_plain_bearing", "pages": [890, 891, 892],
     "table": "润滑型向心关节轴承（表 8-1-61）",
     "columns": {"designation": "bearing code", "sealed": "-2RS", "d": "bore, mm", "D": "outside diameter, mm", "B": "inner ring width, mm", "C": "outer ring width, mm",
                 "dk": "sphere diameter, mm", "d1": "inner ring shoulder, mm", "rs_min": "chamfer, mm", "r1s_min": "chamfer, mm", "Cr_kN": "dynamic rating, kN",
                 "C0r_kN": "static rating, kN", "alpha_deg": "tilt angle, deg", "mass_kg": "mass, kg", "da_max": "shaft shoulder max, mm", "da_min": "shaft shoulder min, mm",
                 "Da_max": "housing shoulder max, mm", "Da_min": "housing shoulder min, mm", "Db_max": "mm", "Db_min": "mm", "ra_max": "mm", "rb_max": "mm"},
     "extract": spherical_plain},
]


_SLEWING = {"8-2-132": "01", "8-2-133": "13"}
_SLEWING_GEAR = {"型号_无齿式": "none", "型号_外齿式": "external", "型号_内齿式": "internal"}


def slewing_bearings(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 2300 slewing bearings: single-row four-point contact ball (01 series, table 8-2-132) and
    three-row roller (13 series, table 8-2-133), from the vision transcriptions. Each printed line names
    a gearless, an external and an internal designation; each becomes one row, the gearless one once."""
    rows, issues, seen = [], [], set()
    for table, series in _SLEWING.items():
        for page, t in _ocr_tables([table]):
            for raw in t["rows"]:
                c = dict(zip(t["columns"], raw))
                hole, bolt = re.fullmatch(r"(\d+(?:\.\d+)?) \((M\d+)\)", c["φ"]).groups()
                base = {"series": series, "curve": c["承载曲线图编号"],
                        **{k: _txt(c[k]) for k in ("D", "d", "H", "D1", "D2", "n", "n1", "H1", "h", "b", "x")},
                        "hole_d": float(hole), "bolt_size": bolt, "D3": _txt(c.get("D3", "")), "d1": _txt(c.get("d1", "")),
                        "mass_kg": _txt(c["W"])}
                for col, gear in _SLEWING_GEAR.items():
                    code = re.sub(r"\s+", "", c[col])
                    if code in seen:
                        continue
                    seen.add(code)
                    prefix, mid, dl = code.split(".")
                    r = {"designation": code, "gear": gear, "DL": float(dl), **base}
                    if gear == "none":
                        r.update({"m": None, "De": None, "z": None, "Z_1e4N": None, "T_1e4N": None})
                    else:
                        side = "外齿" if gear == "external" else "内齿"
                        r.update({"m": _txt(c["m"]), "De": _txt(c[f"De_{side}"]), "z": _txt(c[f"z_{side}"]),
                                  "Z_1e4N": _txt(c["Z"]), "T_1e4N": _txt(c["T"])})
                    problems = []
                    D, d, DL = r["D"], r["d"], r["DL"]
                    if not (prefix[:2] == series and d < r["D2"] < DL < r["D1"] < D):
                        problems.append("series prefix, d < D2 < DL < D1 < D")
                    if series == "01" and not (d < r["d1"] < DL < r["D3"] < r["D1"]):
                        problems.append("d < d1 < DL < D3 < D1")
                    if not (r["H1"] < r["H"] and r["h"] < r["H"] and r["b"] <= r["H"] < D):
                        problems.append("H1 < H, h < H, b <= H < D")
                    if gear == "external" and not (abs(r["De"] - r["m"] * (r["z"] + 2.8)) < 0.01 and r["De"] > D and r["Z_1e4N"] < r["T_1e4N"]):
                        problems.append("external De = m(z + 2.8) > D")
                    if gear == "internal" and not (abs(r["De"] - r["m"] * (r["z"] - 0.6)) < 0.01 and r["De"] < d and r["Z_1e4N"] < r["T_1e4N"]):
                        problems.append("internal De = m(z - 0.6) < d")
                    if problems:
                        r["status"] = "unverified"
                        issues.append(f"p{page} {code}: " + "; ".join(problems) + " do not hold")
                    rows.append(r)
    return rows, issues


SPECS += [
    {**_OCR, "id": "JB/T 2300", "year": 2011, "iso": None,
     "description_zh": "回转支承（JB/T 2300）：单排四点接触球式（01 系列，无齿式 010、外齿式 011/012、内齿式 013/014）和三排滚柱式（13 系列，130~134）。按型号（滚道中心径 DL）给出外径 D、内径 d、高 H、内外圈安装螺栓孔分布圆 D1/D2、孔数 n 与孔径 φ（及螺栓规格）、结构尺寸 D3/d1/H1/h、齿宽 b、变位系数 x、模数 m、齿顶圆 De、齿数 z、齿轮圆周力和质量。用于起重机、挖掘机、转台的回转支承选型和建模。",
     "description_en": "Slewing bearings (JB/T 2300): single-row four-point contact ball (01 series: gearless 010, external gear 011/012, internal gear 013/014) and three-row roller (13 series, 130..134). By designation (raceway diameter DL): outside diameter D, bore d, height H, outer and inner ring bolt circles D1/D2, hole count n and hole diameter phi (with the bolt size), ring dimensions D3/d1/H1/h, face width b, profile shift x, module m, tip diameter De, teeth z, tooth tangential force and mass. Used to select and model slewing rings of cranes, excavators and turntables.",
     "title": "Slewing bearings", "title_zh": "回转支承", "family": "slewing_bearing", "pages": [1311, 1312, 1313, 1314, 1315, 1316],
     "table": "单排四点接触球式回转支承（表 8-2-132）、三排滚柱式回转支承（表 8-2-133）",
     "columns": {"designation": "type.load group.DL, e.g. 011.30.500", "gear": "none | external | internal", "DL": "raceway centre diameter, mm",
                 "series": "01 single-row ball | 13 three-row roller", "curve": "load curve number", "D": "outside diameter, mm", "d": "bore, mm",
                 "H": "overall height, mm", "D1": "outer ring bolt circle, mm", "D2": "inner ring bolt circle, mm", "n": "bolt holes per ring",
                 "hole_d": "bolt hole diameter phi, mm", "bolt_size": "bolt thread printed under phi", "n1": "lubrication holes", "D3": "outer ring inner diameter (01), mm",
                 "d1": "inner ring outer diameter (01), mm", "H1": "ring height, mm", "h": "step between the rings, mm", "b": "face width, mm",
                 "x": "radial profile shift coefficient", "m": "module, mm", "De": "tip diameter, mm", "z": "teeth", "Z_1e4N": "tangential force, normalized, 10^4 N",
                 "T_1e4N": "tangential force, quenched and tempered, 10^4 N", "mass_kg": "mass, kg"},
     "extract": slewing_bearings},
]


def bevel_modules(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 12368 standard modules of bevel gears (table 15-3-5), read from the text layer between the
    caption and table 15-3-6; the series must rise."""
    from extract import page_text  # noqa: PLC0415 - sits next to this file

    text = page_text(pdf_dir, 3, 1217)
    body = text[text.index("GB/T12368"):text.index("表15-3-6")]
    mods = [float(x) for x in re.findall(r"^\s*(\d+(?:\.\d+)?)\s*$", body.split("mm", 1)[1], re.M)]
    issues = [] if mods == sorted(set(mods)) and len(mods) == 39 else [f"p1217: {len(mods)} modules, not a rising series of 39"]
    return [{"designation": f"{m:g}", "module": m} for m in mods], issues


def bevel_tooth_form(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 12369 basic tooth form of straight and helical bevel gears (row of table 15-3-2)."""
    from extract import page_text  # noqa: PLC0415 - sits next to this file

    m = re.search(r"GB/T12369—\s*1990\s*(\d+)°\s*(\d+(?:\.\d+)?)\s*(\d+(?:\.\d+)?)", page_text(pdf_dir, 3, 1213))
    if not m:
        return [], ["p1213: GB/T 12369 row not found"]
    alpha, ha, c = (float(x) for x in m.groups())
    issues = [] if (alpha, ha) == (20.0, 1.0) and 0 < c < 0.5 else [f"p1213: alpha {alpha}, ha* {ha}, c* {c} out of range"]
    return [{"designation": "GB/T 12369", "alpha_deg": alpha, "ha_star": ha, "c_star": c}], issues


SPECS += [
    {"id": "GB/T 12368", "year": 1990, "iso": None, "key": "designation", "vol": 3, "pages": [1217],
     "description_zh": "锥齿轮模数（GB/T 12368）：直齿、斜齿和曲线齿锥齿轮大端端面模数的标准系列 1~50 mm。锥齿轮选模数时取此系列，不在系列内的模数作为冲突提示。",
     "description_en": "Bevel gear modules (GB/T 12368): the standard series of large-end transverse modules of straight, helical and spiral bevel gears, 1 to 50 mm. Bevel gear modules are taken from this series; any other module is raised as a conflict.",
     "title": "Bevel gears - Modules", "title_zh": "锥齿轮模数", "family": "bevel_gear", "table": "标准系列模数（表 15-3-5，GB/T 12368—1990）",
     "columns": {"designation": "module, e.g. 3", "module": "large-end module, mm"}, "extract": bevel_modules},
    {"id": "GB/T 12369", "year": 1990, "iso": None, "key": "designation", "vol": 3, "pages": [1213],
     "description_zh": "直齿及斜齿锥齿轮基本齿廓（GB/T 12369）：齿形角 α、齿顶高系数 ha*、顶隙系数 c*。锥齿轮按大端背锥上的当量齿轮用此齿廓生成齿形。",
     "description_en": "Basic tooth profile of straight and helical bevel gears (GB/T 12369): pressure angle alpha, addendum coefficient ha* and clearance coefficient c*. The bevel tooth is generated with this profile on the virtual gear of the large-end back cone.",
     "title": "Straight bevel gears - Basic rack tooth profile", "title_zh": "直齿及斜齿锥齿轮基本齿廓", "family": "bevel_gear",
     "table": "锥齿轮的常用齿形制（表 15-3-2）", "columns": {"designation": "standard", "alpha_deg": "pressure angle, deg", "ha_star": "addendum coefficient",
                                                     "c_star": "clearance coefficient"}, "extract": bevel_tooth_form},
]


def _coarse_pitch() -> dict[str, float]:
    import json

    return {r["designation"]: r["pitch"] for r in json.loads((INVENTORY.parent / "library" / "L1" / "gb-t-196.json").read_text())["rows"] if r.get("coarse")}


def _size_cols(rows_t: list, start: int = 1) -> list[int]:
    """Cell indexes of the sizes in a ruled table whose first row prints the thread sizes; other rows
    leave the same cells empty where the sizes row does."""
    return [j for j in range(start, len(rows_t[0])) if _cell(rows_t[0], j)]


def _span(text: str) -> tuple[float, float] | None:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*~\s*(\d+(?:\.\d+)?)\s*", text or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def _series(text: str) -> tuple[list[float], list[float]]:
    """A printed l series: all values, and the ones printed in brackets (to be avoided)."""
    vals = [v.strip() for v in re.split(r"[,，]", text) if v.strip()]
    return [float(v.strip("()（）")) for v in vals], [float(v.strip("()（）")) for v in vals if v.startswith(("(", "（"))]


STUD_LEFT = [12, 14, 16, 18, 20, 22, 25, 28, 30, 32, 35, 38, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 110, 120, 130]
STUD_RIGHT = [140, 150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 280, 300]
STUD_AVOID = [14, 18, 22, 28, 32, 38, 55, 65, 75, 85, 95]


def _stud_cells(text: str, series: list[int]) -> list[tuple[float, float | None]]:
    out = []
    for part in filter(None, (p.strip() for p in text.split(";"))):
        span, b = part.split(":")
        lo, hi = _span(span) or (float(span), float(span))
        out += [(float(l), _txt(b)) for l in series if lo <= l <= hi]
    return out


def studs(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 897-900 double end studs (table 6-1-105) from the vision transcription: screw-in length bm
    per standard and the nut end thread length b for every length of the staircase. A length row inside
    a size's range with an empty cell (130 for M12 and up) takes the b printed above the right rule
    (note 1: lengths of the right series read the b above the right thick rule)."""
    coarse = _coarse_pitch()
    rows, issues = [], []
    for page, t in _ocr_tables(["6-1-105"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            size = c["螺纹规格d"].strip("()")
            d = float(size[1:])
            right = _stud_cells(c["b_右l系列"], STUD_RIGHT)
            pairs = [(l, b if b is not None else (right[0][1] if right else None)) for l, b in _stud_cells(c["b_左l系列"], STUD_LEFT)] + right
            r = {"designation": size, "d": d, "pitch": coarse.get(size), "avoid": c["螺纹规格d"].startswith("("),
                 **{f"bm_{n}": _txt(c[f"bm_GB/T{n}"]) for n in (897, 898, 899, 900)},
                 "lengths": [l for l, _ in pairs], "b": [b for _, b in pairs], "avoid_lengths": [l for l, _ in pairs if l in STUD_AVOID]}
            ok = (r["pitch"] and all(b is not None and b < l for l, b in pairs) and r["b"] == sorted(r["b"]) and r["bm_900"] == 2 * d
                  and r["bm_899"] is not None and abs(r["bm_899"] - 1.5 * d) <= 1 and r["bm_897"] in (None, d)
                  and (r["bm_898"] is None or abs(r["bm_898"] - 1.25 * d) <= 0.5))
            if not ok:
                r["status"] = "unverified"
                issues.append(f"p{page} {size}: coarse pitch, b < l rising with l and bm = 1d / 1.25d / 1.5d / 2d do not hold")
            rows.append(r)
    return rows, issues


_NUT_SIZES = "6-1-135"


def _nuts(m_col: str, e_col: str, dw_col: str, sizes: tuple[str, ...] | None = None) -> tuple[list[dict], list[str]]:
    coarse = _coarse_pitch()
    rows, issues = [], []
    for page, t in _ocr_tables([_NUT_SIZES]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            size = c["螺纹规格D"].strip("()")
            if _txt(c[m_col]) is None or (sizes and size not in sizes):
                continue
            r = {"designation": size, "d": float(size[1:]), "pitch": coarse.get(size), "avoid": c["螺纹规格D"].startswith("("),
                 "s": _txt(c["s"]), "e_min": _txt(c[e_col]), "dw_min": _txt(c[dw_col]), "m": _txt(c[m_col])}
            if not (r["pitch"] and r["dw_min"] < r["s"] < r["e_min"] and 0 < r["m"] < 1.2 * r["d"] + 1):
                r["status"] = "unverified"
                issues.append(f"p{page} {size}: dw < s < e, m < 1.2 d + 1 and a coarse pitch do not hold")
            rows.append(r)
    ms = [r["m"] for r in rows]
    if ms != sorted(ms):
        issues.append("m does not rise with the size")
    return rows, issues


def hex_nuts(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 6170 style 1 hexagon nuts (table 6-1-135, the GB/T 6170 / 6172.1 columns marked ②)."""
    return _nuts("m_GB/T6170", "e_②", "dw_②")


def thin_nuts(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 6172.1 thin hexagon nuts (table 6-1-135: m of the GB/T 6172.1 / 6174 row, e and dw marked ②)."""
    return _nuts("m_GB/T6172.1_GB/T6174", "e_②", "dw_②")


def taper_pins(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 117 taper pins, taper 1:50 (table 6-3-3): small end d (h10), end radius a, length range and
    the l series; the large end is d + l / 50."""
    rows_t = _inventory_rows("6-3-3")
    by = {_cell(r, 0): r for r in rows_t}
    cols = _size_cols(rows_t, 2)
    series, avoid = _series(_cell(by["l系列"], 2))
    rows, issues = [], []
    for j in cols:
        d, a, span = num(_cell(rows_t[0], j)), num(_cell(by["a≈"], j)), _span(_cell(by["商品规格l"], j).replace(" ", ""))
        if span is None:
            issues.append(f"d {d:g}: no length range")
            continue
        r = {"designation": f"{d:g}", "d": d, "a": a, "lengths": [l for l in series if span[0] <= l <= span[1]]}
        if not (0 < a < d / 4 and r["lengths"] and r["lengths"][0] == span[0] and r["lengths"][-1] == span[1]):
            r["status"] = "unverified"
            issues.append(f"d {d:g}: a < d/4 and a length range on the l series do not hold")
        rows.append(r)
    return rows, issues


def anchor_bolts(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 799 anchor bolts (table 6-1-99): thread length b, bend D, hook height h, developed length
    l1 = l + k, length range on the l series."""
    rows_t = _inventory_rows("6-1-99")
    sizes = [(j, _cell(rows_t[0], j)) for j in _size_cols(rows_t)]
    vals = [r for r in rows_t[1][1:] if r]
    series, _ = _series(_cell(rows_t[2], 1))
    coarse = _coarse_pitch()
    rows, issues = [], []
    for (_, size), v in zip(sizes, vals):
        b, bend, h, l1, lo, hi = v[0], v[1], v[2], v[3], v[4], v[5]
        lo_hi = (num(lo.rstrip("~")), num(hi))
        d = float(size[1:])
        r = {"designation": size, "d": d, "pitch": coarse.get(size), "b_min": num(b), "D": num(bend), "h": num(h),
             "l1_extra": num(l1.replace("l+", "")), "lengths": [l for l in series if lo_hi[0] <= l <= lo_hi[1]]}
        if not (r["pitch"] and d < r["b_min"] < r["lengths"][0] and r["h"] > r["D"] and r["lengths"] and r["lengths"][-1] == lo_hi[1]):
            r["status"] = "unverified"
            issues.append(f"{size}: d < b < l, h > D and a length range on the l series do not hold")
        rows.append(r)
    return rows, issues


def anchor_installation(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Anchor bolt installation by thread size (tables 1-12-4, 1-12-5, 1-12-8): base hole D > d, the
    exposed length above the base L3 = 2d and thread length L0 = 3d for one nut and washer, the bolt end
    beyond the nuts 1.5P..5P for two nuts, and the minimum embedment of hooked and anchor plate bolts."""
    rows, issues = [], []
    holes = {raw[0]: _txt(raw[1]) for _, t in _ocr_tables(["1-12-4"]) for raw in t["rows"]}
    embed = [(_span(raw[0]), raw[1], raw[2]) for _, t in _ocr_tables(["1-12-8"]) for raw in t["rows"]]
    exposed = [raw[1] for _, t in _ocr_tables(["1-12-5"]) for raw in t["rows"]]
    if not (exposed and "L3 ≈ 2d" in exposed[0] and "L0 ≈ 3d" in exposed[0] and "(1.5~5)P" in exposed[1]):
        issues.append("table 1-12-5: exposed length rules not found")

    def rng(text: str) -> list[float] | None:
        sp = _span(text)
        return [sp[0], sp[1]] if sp else ([float(text)] * 2 if _txt(text) else None)

    for size, D in holes.items():
        d = float(size[1:])
        e = next(((rng(hk), rng(an)) for sp, hk, an in embed if sp and sp[0] <= d <= sp[1]), (None, None))
        r = {"designation": size, "d": d, "base_hole_D": D, "L3": 2 * d, "L0": 3 * d, "L2_min_P": 1.5, "L2_max_P": 5.0,
             "embed_hooked": e[0], "embed_anchor_plate": e[1]}
        if not (D > d):
            r["status"] = "unverified"
            issues.append(f"{size}: base hole D > d does not hold")
        rows.append(r)
    return rows, issues


def countersunk_screws(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 68 slotted countersunk head screws (table 6-1-114, the GB/T 68 / GB/T 69 block): head dk, k,
    slot n and t, length range. Table 6-1-114 prints no l series, so the lengths are the printed range
    ends plus the l series of table 6-1-111 (same technical conditions) between them."""
    rows_t = _inventory_rows("6-1-114")
    series, _ = _series(_cell(next(r for r in _inventory_rows("6-1-111") if _cell(r, 0) == "l系列"), 2))
    coarse = _coarse_pitch()
    cols = _size_cols(rows_t, 3)
    head = next(r for r in rows_t if "GB/T68" in _cell(r, 0) and "d (最大)" in _cell(r, 1))
    tcell = next(r for r in rows_t if "GB/T68" in _cell(r, 2) and "t" in _cell(r, 1))
    lens = next(r for r in rows_t if "f≈" in _cell(r, 1))
    general = rows_t[1]
    rows, issues = [], []
    for k, j in enumerate(cols):
        size = _cell(rows_t[0], j).strip("()")
        a, b, n = (num(x) for x in general[j])
        dk, kk, rr = (num(x) for x in head[j])
        t68, _ = (num(x) for x in tcell[j])
        f, span = num(lens[j][0]), _span(lens[j][1])
        r = {"designation": size, "d": float(size[1:]), "pitch": coarse.get(size), "avoid": _cell(rows_t[0], j).startswith("("),
             "dk": dk, "k": kk, "r_max": rr, "n": n, "t_min": t68, "b_min": b, "a_max": a, "f": f,
             "lengths": sorted({span[0], span[1], *(l for l in series if span[0] < l < span[1])})}
        if not (r["pitch"] and r["d"] < dk < 2.2 * r["d"] and t68 < kk < dk and n < r["d"]):
            r["status"] = "unverified"
            issues.append(f"{size}: d < dk < 2.2 d and t < k do not hold")
        rows.append(r)
    return rows, issues


def socket_countersunk_screws(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 70.3 hexagon socket countersunk head screws (table 6-1-116, second block): b, ds, dk, k, t,
    e, s and length range on the l series printed below."""
    rows_t = _inventory_rows("6-1-116")
    k0 = next(i for i, r in enumerate(rows_t) if i > 0 and _cell(r, 0) == "螺纹规格d")
    sizes_row, block = rows_t[k0], rows_t[k0 + 1]
    series, _ = _series(_cell(next(r for r in rows_t[k0:] if _cell(r, 0) == "l系列"), 2))
    coarse = _coarse_pitch()
    rows, issues = [], []
    for j in _size_cols([sizes_row], 2):
        size = _cell(sizes_row, j).strip("()")
        v = block[j]
        b, ds, dk, kk, t, e, s, span = *(num(x) for x in v[:7]), _span(v[7])
        r = {"designation": size, "d": float(size[1:]), "pitch": coarse.get(size), "avoid": _cell(sizes_row, j).startswith("("),
             "b": b, "ds_max": ds, "dk": dk, "k": kk, "t_min": t, "e_min": e, "s": s,
             "lengths": [l for l in series if span[0] <= l <= span[1]]}
        if not (r["pitch"] and ds == r["d"] and r["d"] < dk and t < kk and s < e and r["lengths"] and r["lengths"][0] == span[0] and r["lengths"][-1] == span[1]):
            r["status"] = "unverified"
            issues.append(f"{size}: ds = d < dk, t < k, s < e and the length range do not hold")
        rows.append(r)
    return rows, issues


def slotted_set_screws(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 71/72/73/74/75 slotted set screws (table 6-1-117): slot n, t, point diameters d1, d2, dz, dt,
    dp, dog length z (GB/T 75 long dog, GB/T 72) and the length range per standard on the l series."""
    rows_t = _inventory_rows("6-1-117")
    by = {_cell(r, 0): r for r in rows_t}
    pts = next(r for r in rows_t if _cell(r, 0).startswith("n(公称)"))
    zrow, lrow = by["z"], next(r for r in rows_t if _cell(r, 0).startswith("商品规格"))
    series, _ = _series(_cell(by["l系列"], 2))
    coarse = _coarse_pitch()
    rows, issues = [], []
    for j in _size_cols(rows_t, 2):
        size = _cell(rows_t[0], j)
        n, t, d1, d2, dz, dt, dp = (_txt(x) for x in pts[j])
        z75, z72 = (_txt(x) for x in zrow[j])
        spans = dict(zip((71, 72, 73, 74, 75), (_span(x) for x in lrow[j])))
        r = {"designation": size, "d": float(size[1:]), "pitch": num(_cell(rows_t[1], j)), "n": n, "t_max": t, "d1": d1, "d2": d2, "dz_max": dz,
             "dt_max": dt, "dp_max": dp, "z_75": z75, "z_72": z72,
             **{f"lengths_{k}": [l for l in series if sp[0] <= l <= sp[1]] if sp else [] for k, sp in spans.items()}}
        if not (r["pitch"] == coarse.get(size) and dp < r["d"] and n < dp and t < r["d"] and all(not sp or r[f"lengths_{k}"][-1] == sp[1] for k, sp in spans.items())):
            r["status"] = "unverified"
            issues.append(f"{size}: pitch, n < dp < d and the length ranges do not hold")
        rows.append(r)
    return rows, issues


def socket_set_screws(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 77/78/79/80 hexagon socket set screws (table 6-1-118): point diameters dp, dt, dz, socket e
    and s, dog length z (short GB/T 79 ... long) and the length range per standard on the l series. The
    socket depth t is drawn but not printed."""
    rows_t = _inventory_rows("6-1-118")
    by = {_cell(r, 0): r for r in rows_t}
    pts = next(r for r in rows_t if "p" in _cell(r, 0) and "s(公称)" in _cell(r, 0))
    zrow = by["z(最大)"]
    lrows = {int(re.sub(r"\D", "", _cell(r, 1))): r for r in rows_t if re.fullmatch(r"GB/T\s*(77|78|79|80)", _cell(r, 1))}
    series, _ = _series(_cell(by["l系列"], 2))
    coarse = _coarse_pitch()
    rows, issues = [], []
    for j in _size_cols(rows_t, 2):
        size = _cell(rows_t[0], j)
        dp, dt, dz, e, s = (_txt(x) for x in pts[j])
        zs, zl = (_txt(x) for x in zrow[j])
        r = {"designation": size, "d": float(size[1:]), "pitch": num(_cell(rows_t[1], j)), "dp_max": dp, "dt_max": dt, "dz_max": dz, "e_min": e, "s": s,
             "z_short": zs, "z_long": zl}
        for k, lr in lrows.items():
            sp = _span(_cell(lr, j))
            r[f"lengths_{k}"] = [l for l in series if sp[0] <= l <= sp[1]] if sp else []
        if not (r["pitch"] == coarse.get(size) and s < e and dp < r["d"] and zs < zl and all(r[f"lengths_{k}"] for k in lrows)):
            r["status"] = "unverified"
            issues.append(f"{size}: pitch, s < e, dp < d, z short < long and the length ranges do not hold")
        rows.append(r)
    return rows, issues


_THREADED = {"designation": "thread size", "d": "thread diameter, mm", "pitch": "coarse pitch (GB/T 196), mm", "avoid": "printed in brackets (avoid)"}

SPECS += [
    {**_OCR, "id": "GB/T 897", "year": 1988, "iso": None, "pages": [130],
     "description_zh": "双头螺柱（GB/T 897 bm=1d、GB/T 898 bm=1.25d、GB/T 899 bm=1.5d、GB/T 900 bm=2d）：按螺纹规格给出四种拧入端长度 bm，以及每个公称长度 l 的旋螺母端螺纹长度 b。bm=d 一般用于钢对钢，bm=(1.25~1.5)d 用于钢对铸铁，bm=2d 用于钢对铝合金（表注 5）。用于螺柱连接的拧入深度、长度和螺纹长度选型。",
     "description_en": "Double end studs (GB/T 897 bm = 1d, GB/T 898 bm = 1.25d, GB/T 899 bm = 1.5d, GB/T 900 bm = 2d): the four screw-in lengths bm by thread size, and the nut end thread length b for each nominal length l. bm = d is for steel into steel, (1.25..1.5)d into cast iron and 2d into aluminium alloy (note 5). Used to choose the screw-in length, length and thread length of stud joints.",
     "title": "Double end studs", "title_zh": "双头螺柱", "family": "stud_joint",
     "table": "双头螺柱（表 6-1-105，摘自 GB/T 897~900—1988）",
     "columns": {**_THREADED, "bm_897": "screw-in length bm = 1d (GB/T 897), mm", "bm_898": "bm = 1.25d (GB/T 898), mm", "bm_899": "bm = 1.5d (GB/T 899), mm",
                 "bm_900": "bm = 2d (GB/T 900), mm", "lengths": "nominal lengths l (from the screw-in end shoulder to the nut end), mm",
                 "b": "nut end thread length for each length (same order), mm; the 130 row of M12 and up takes the b above the right rule (note 1)",
                 "avoid_lengths": "lengths printed in brackets"},
     "extract": studs},
    {**_OCR, "id": "GB/T 6170", "year": 2000, "iso": "ISO 4032", "pages": [157],
     "description_zh": "1 型六角螺母（GB/T 6170，A/B 级）：按螺纹规格给出对边 s、对角 e、支承面直径 dw 和螺母高度 m。螺栓、螺柱、地脚螺栓连接的标准螺母。",
     "description_en": "Hexagon nuts, style 1 (GB/T 6170, grades A and B): width across flats s, width across corners e, bearing face diameter dw and nut height m by thread size. The standard nut of bolted, stud and anchor bolt joints.",
     "title": "Hexagon nuts, style 1", "title_zh": "1 型六角螺母", "family": "hex_nut",
     "table": "表 6-1-135（摘自 GB/T 41、GB/T 6170、GB/T 6172.1、GB/T 6174—2000）",
     "columns": {**_THREADED, "s": "width across flats, mm", "e_min": "width across corners min, mm", "dw_min": "bearing face diameter min, mm", "m": "height max, mm"},
     "extract": hex_nuts},
    {**_OCR, "id": "GB/T 6172.1", "year": 2000, "iso": "ISO 4035", "pages": [157],
     "description_zh": "六角薄螺母（GB/T 6172.1）：按螺纹规格给出 s、e、dw 和薄螺母高度 m。用作防松的锁紧螺母（如地脚螺栓的双螺母）。",
     "description_en": "Thin hexagon nuts (GB/T 6172.1): s, e, dw and the thin nut height m by thread size. Used as lock nuts, as in the double nuts of anchor bolts.",
     "title": "Hexagon thin nuts", "title_zh": "六角薄螺母", "family": "hex_nut",
     "table": "表 6-1-135（摘自 GB/T 41、GB/T 6170、GB/T 6172.1、GB/T 6174—2000）",
     "columns": {**_THREADED, "s": "width across flats, mm", "e_min": "width across corners min, mm", "dw_min": "bearing face diameter min, mm", "m": "height max, mm"},
     "extract": thin_nuts},
    {"id": "GB/T 117", "year": 2000, "iso": "ISO 2339", "key": "designation", "vol": 2, "pages": [243],
     "description_zh": "圆锥销（GB/T 117，锥度 1:50，A 型磨削）：按小端直径 d（h10）给出端部倒圆 a、商品长度范围与 l 系列。大端直径为 d + l/50。用于两零件的定位，可多次拆装。",
     "description_en": "Taper pins (GB/T 117, taper 1:50, type A ground): end radius a, length range and the l series by small end diameter d (h10). The large end is d + l/50. Used to locate two parts on each other, removable many times.",
     "title": "Taper pins", "title_zh": "圆锥销", "family": "taper_pin", "table": "圆锥销（表 6-3-3，摘自 GB/T 117—2000）",
     "columns": {"designation": "small end diameter d", "d": "small end diameter (h10), mm", "a": "end radius, mm", "lengths": "lengths of the l series within the range, mm"},
     "extract": taper_pins},
    {"id": "GB/T 799", "year": 1988, "iso": None, "key": "designation", "vol": 2, "pages": [124],
     "description_zh": "地脚螺栓（GB/T 799，弯钩式）：按螺纹规格给出螺纹长度 b、弯钩内径 D、钩高 h、展开长度 l1 = l + 常数和商品长度。与基础浇筑在一起，固定设备底座。",
     "description_en": "Anchor bolts (GB/T 799, hooked): thread length b, bend diameter D, hook height h, developed length l1 = l + constant and the commercial lengths by thread size. Cast into the foundation to hold machine bases down.",
     "title": "Anchor bolts", "title_zh": "地脚螺栓", "family": "anchor_bolt", "table": "地脚螺栓（表 6-1-99，摘自 GB/T 799—1988）",
     "columns": {**{k: v for k, v in _THREADED.items() if k != "avoid"}, "b_min": "thread length min, mm", "D": "hook bend diameter, mm", "h": "hook height, mm",
                 "l1_extra": "developed length l1 = l + this, mm", "lengths": "lengths of the l series within the range, mm"},
     "extract": anchor_bolts},
    {**_OCR, "id": "Anchor bolt installation", "year": None, "vol": 1, "pages": [779, 781],
     "description_zh": "地脚螺栓安装尺寸（手册第 1 卷第 12 章）：按螺纹规格给出设备底座地脚螺栓孔径 D（d < D，表 1-12-4）、一个螺母一个垫圈时底座上方外露长度 L3 ≈ 2d 与螺纹长度 L0 ≈ 3d、双螺母时螺栓端部外露 L2 ≈ (1.5~5)P（表 1-12-5），以及弯钩式和锚定式的最小埋入深度（表 1-12-8，100 号混凝土）。用于地脚螺栓长度与外露长度的校核。",
     "description_en": "Anchor bolt installation (handbook vol. 1, chapter 12) by thread size: base hole D in the machine base (d < D, table 1-12-4), the exposed length above the base L3 = 2d and thread length L0 = 3d with one nut and washer, the bolt end beyond double nuts L2 = (1.5..5)P (table 1-12-5), and the minimum embedment of hooked and anchor plate bolts (table 1-12-8, grade 100 concrete). Used to check anchor bolt length and exposed length.",
     "title": "Anchor bolts - Installation", "title_zh": "地脚螺栓安装尺寸", "family": "anchor_bolt",
     "table": "地脚螺栓的种类和选用（表 1-12-4）、地脚螺栓的外露长度（表 1-12-5）、地脚螺栓埋入深度（表 1-12-8）",
     "columns": {"designation": "thread size", "d": "thread diameter, mm", "base_hole_D": "bolt hole in the machine base, mm", "L3": "exposed length above the base (one nut, one washer) = 2d, mm",
                 "L0": "thread length = 3d, mm", "L2_min_P": "bolt end beyond double nuts, min, pitches", "L2_max_P": "bolt end beyond double nuts, max, pitches",
                 "embed_hooked": "minimum embedment of a hooked bolt [low, high], mm; null when table 1-12-8 has none",
                 "embed_anchor_plate": "minimum embedment with an anchor plate [low, high], mm"},
     "extract": anchor_installation},
    {"id": "GB/T 68", "year": 2000, "iso": "ISO 2009", "key": "designation", "vol": 2, "pages": [135, 138],
     "description_zh": "开槽沉头螺钉（GB/T 68，90° 沉头）：按螺纹规格给出头部直径 dk、头高 k、槽宽 n、槽深 t、螺纹长度 b 和长度。表 6-1-114 未印 l 系列，长度取本表长度范围端点与表 6-1-111（技术条件相同）的 l 系列中位于范围内的值。头部沉入 90° 锥形沉孔，与零件表面平齐。",
     "description_en": "Slotted countersunk head screws (GB/T 68, 90 degree head): head diameter dk, head height k, slot n and t, thread length b and lengths by thread size. Table 6-1-114 prints no l series: the lengths are the printed range ends plus the values of the l series of table 6-1-111 (same technical conditions) between them. The head sinks flush into a 90 degree countersink.",
     "title": "Slotted countersunk head screws", "title_zh": "开槽沉头螺钉", "family": "countersunk_screw",
     "table": "开槽圆柱头、盘头、沉头、半沉头螺钉（表 6-1-114，GB/T 68、GB/T 69—2000）；l 系列见表 6-1-111",
     "columns": {**_THREADED, "dk": "head diameter max, mm", "k": "head height max, mm", "r_max": "fillet max, mm", "n": "slot width, mm", "t_min": "slot depth min (GB/T 68), mm",
                 "b_min": "thread length min, mm", "a_max": "mm", "f": "mm", "lengths": "nominal lengths (overall, head included), mm"},
     "extract": countersunk_screws},
    {"id": "GB/T 70.3", "year": 2008, "iso": "ISO 10642", "key": "designation", "vol": 2, "pages": [141],
     "description_zh": "内六角沉头螺钉（GB/T 70.3，头部 90°~92°）：按螺纹规格给出螺纹长度 b、头部直径 dk、头高 k、内六角对边 s 与深度 t 和长度系列。头部沉入锥形沉孔，与零件表面平齐。",
     "description_en": "Hexagon socket countersunk head screws (GB/T 70.3, head 90..92 degrees): thread length b, head diameter dk, head height k, socket s and depth t, and the lengths by thread size. The head sinks flush into a countersink.",
     "title": "Hexagon socket countersunk head screws", "title_zh": "内六角沉头螺钉", "family": "countersunk_screw",
     "table": "内六角平圆头螺钉、内六角沉头螺钉（表 6-1-116，摘自 GB/T 70.2、GB/T 70.3—2008）",
     "columns": {**_THREADED, "b": "thread length (reference), mm", "ds_max": "shank diameter max, mm", "dk": "head diameter max, mm", "k": "head height max, mm",
                 "t_min": "socket depth min, mm", "e_min": "socket across corners min, mm", "s": "socket across flats, mm", "lengths": "nominal lengths (overall), mm"},
     "extract": socket_countersunk_screws},
    {"id": "GB/T 71", "year": 1985, "iso": None, "key": "designation", "vol": 2, "pages": [142],
     "description_zh": "开槽紧定螺钉（GB/T 71 锥端、GB/T 72 锥端定位、GB/T 73 平端、GB/T 74 凹端、GB/T 75 长圆柱端）：按螺纹规格给出槽宽 n、槽深 t、端部直径 dt/dp/dz/d1/d2、圆柱端长 z 与各标准的长度。拧入轮毂螺纹孔，端部顶紧轴面。",
     "description_en": "Slotted set screws (GB/T 71 cone point, GB/T 72 cone point for locating, GB/T 73 flat point, GB/T 74 cup point, GB/T 75 long dog point): slot n and t, point diameters dt, dp, dz, d1, d2, dog length z and the lengths of each standard by thread size. Screwed into a tapped hub hole, the point bears on the shaft.",
     "title": "Slotted set screws", "title_zh": "开槽紧定螺钉", "family": "set_screw", "table": "开槽紧定螺钉（表 6-1-117，摘自 GB/T 71~75）",
     "columns": {**{k: v for k, v in _THREADED.items() if k != "avoid"}, "n": "slot width, mm", "t_max": "slot depth max, mm", "d1": "GB/T 72 point, mm", "d2": "GB/T 72 hole (recommended), mm",
                 "dz_max": "cup point (GB/T 74), mm", "dt_max": "cone point tip (GB/T 71), mm", "dp_max": "flat or dog point (GB/T 73, 75), mm",
                 "z_75": "dog length (GB/T 75), mm", "z_72": "point length (GB/T 72), mm", "lengths_71": "GB/T 71 lengths, mm", "lengths_72": "GB/T 72 lengths, mm",
                 "lengths_73": "GB/T 73 lengths, mm", "lengths_74": "GB/T 74 lengths, mm", "lengths_75": "GB/T 75 lengths, mm"},
     "extract": slotted_set_screws},
    {"id": "GB/T 77", "year": 2007, "iso": "ISO 4026", "key": "designation", "vol": 2, "pages": [143],
     "description_zh": "内六角紧定螺钉（GB/T 77 平端、GB/T 78 锥端、GB/T 79 圆柱端、GB/T 80 凹端）：按螺纹规格给出端部直径 dp/dt/dz、内六角对边 s 与对角 e、圆柱端长 z 与各标准的长度。表中未印内六角深度 t。",
     "description_en": "Hexagon socket set screws (GB/T 77 flat point, GB/T 78 cone point, GB/T 79 dog point, GB/T 80 cup point): point diameters dp, dt, dz, socket s and e, dog length z and the lengths of each standard by thread size. The socket depth t is not printed.",
     "title": "Hexagon socket set screws", "title_zh": "内六角紧定螺钉", "family": "set_screw", "table": "内六角紧定螺钉（表 6-1-118，摘自 GB/T 77~80—2007）",
     "columns": {**{k: v for k, v in _THREADED.items() if k != "avoid"}, "dp_max": "flat or dog point, mm", "dt_max": "cone point tip, mm", "dz_max": "cup point, mm",
                 "e_min": "socket across corners min, mm", "s": "socket across flats, mm", "z_short": "short dog, mm", "z_long": "long dog, mm",
                 "lengths_77": "GB/T 77 lengths, mm", "lengths_78": "GB/T 78 lengths, mm", "lengths_79": "GB/T 79 lengths, mm", "lengths_80": "GB/T 80 lengths, mm"},
     "extract": socket_set_screws},
]


def plain_washers(pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 97.1 plain washers, grade A (table 6-1-157, the middle column group): bore d1, outside d2 and
    thickness h by thread size, preferred and non-preferred sizes."""
    rows_t = _inventory_rows("6-1-157")
    rows, issues = [], []
    preferred = True
    for r in rows_t[2:]:
        if _cell(r, 0):
            preferred = "非" not in _cell(r, 0)
        for size, d1, d2, h in zip(r[1], r[5], r[6], r[7]):
            if _txt(d1) is None:
                continue
            d = float(size)
            row = {"designation": f"M{d:g}", "d": d, "preferred": preferred, "d1": num(d1), "d2": num(d2), "h": num(h)}
            if not (d < row["d1"] < row["d2"] and 0 < row["h"] < row["d1"]):
                row["status"] = "unverified"
                issues.append(f"M{d:g}: d < d1 < d2 and h < d1 do not hold")
            rows.append(row)
    rows.sort(key=lambda x: x["d"])
    return rows, issues


SPECS += [
    {"id": "GB/T 97.1", "year": 2002, "iso": "ISO 7089", "key": "designation", "vol": 2, "pages": [175],
     "description_zh": "平垫圈 A 级（GB/T 97.1）：按螺纹规格给出内径 d1、外径 d2 和厚度 h，含优选与非优选尺寸。螺栓、螺柱和地脚螺栓连接的螺母下垫圈。",
     "description_en": "Plain washers, grade A (GB/T 97.1): bore d1, outside diameter d2 and thickness h by thread size, preferred and non-preferred sizes. The washer under the nut of bolt, stud and anchor bolt joints.",
     "title": "Plain washers - Normal series", "title_zh": "平垫圈 A 级", "family": "plain_washer",
     "table": "平垫圈 C 级、平垫圈 A 级、平垫圈倒角型 A 级（表 6-1-157，摘自 GB/T 95、GB/T 97.1、GB/T 97.2—2002）",
     "columns": {"designation": "thread size", "d": "thread diameter, mm", "preferred": "preferred size", "d1": "bore, mm", "d2": "outside diameter, mm", "h": "thickness, mm"},
     "extract": plain_washers},
]


def rivet_holes(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 152.1 rivet holes (table 6-2-4): hole d0 for fine assembly (d 0.6..16) and coarse assembly
    (d 10..36) by rivet diameter d."""
    rows_t = _inventory_rows("6-2-4")
    blocks = [(rows_t[0], rows_t[1], None), (rows_t[2], rows_t[3], rows_t[4])]
    rows, issues = [], []
    for d_row, fine_row, coarse_row in blocks:
        for j in range(3, len(d_row)):
            d = _txt(_cell(d_row, j))
            if d is None:
                continue
            r = {"designation": f"{d:g}", "d": d, "d0_fine": _txt(_cell(fine_row, j)), "d0_coarse": _txt(_cell(coarse_row, j)) if coarse_row else None}
            if not all(x is None or x > d for x in (r["d0_fine"], r["d0_coarse"])) or (r["d0_fine"] or r["d0_coarse"]) is None:
                r["status"] = "unverified"
                issues.append(f"d {d:g}: d0 > d does not hold")
            rows.append(r)
    return rows, issues


def _multiple(text: str, unit: str) -> float | None:
    m = re.search(rf"(\d+(?:\.\d+)?)\s*{unit}", text)
    return float(m.group(1)) if m else None


def rivet_spacing(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 152.1 rivet pitch and edge distances (table 6-2-2) as multiples of the hole d0 and of the
    thinner plate δ, plus note 3's recommendation for non-ferrous or mixed materials (multiples of the
    rivet d)."""
    names = {"外排": "pitch_outer", "中间排 构件受压": "pitch_middle_compression", "中间排 构件受拉": "pitch_middle_tension",
             "平行于载荷的方向 e1": "edge_e1", "垂直于载荷的方向 e2 切割边": "edge_e2_sheared", "垂直于载荷的方向 e2 轧制边": "edge_e2_rolled"}
    rows, issues = [], []
    for _, t in _ocr_tables(["6-2-2"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            mn = c["最小允许距离"]
            r = {"designation": names[c["位置与方向"]], "basis": "d0", "max_d0": _multiple(c["最大允许距离（取两者的小值）"], "d0"),
                 "max_delta": _multiple(c["最大允许距离（取两者的小值）"], "δ"),
                 "min_chain": _multiple(mn.split("；")[0], "d0"), "min_staggered": _multiple(mn.split("；")[-1], "d0")}
            if not (r["max_d0"] and r["max_delta"] and r["min_chain"] and r["min_chain"] <= r["min_staggered"] < r["max_d0"]):
                r["status"] = "unverified"
                issues.append(f"{r['designation']}: min < max does not hold")
            rows.append(r)
        note = next((n for n in t["notes"] if n.startswith("3.")), "")
        m = re.search(r"d = 1\.5δ\+2mm；间距 t = \(2\.5~3\)d；边距 e1 ≥ d，e2 ≥ \(1\.8~2\)d", note)
        if not m:
            issues.append("note 3: non-ferrous recommendation not found")
            continue
        rows += [{"designation": "nonferrous_pitch", "basis": "d", "min_chain": 2.5, "min_staggered": 2.5, "max_d0": None, "max_delta": None, "recommended_max": 3.0},
                 {"designation": "nonferrous_edge_e1", "basis": "d", "min_chain": 1.0, "min_staggered": 1.0, "max_d0": None, "max_delta": None},
                 {"designation": "nonferrous_edge_e2", "basis": "d", "min_chain": 1.8, "min_staggered": 1.8, "max_d0": None, "max_delta": None, "recommended_max": 2.0},
                 {"designation": "nonferrous_diameter", "basis": "δ", "factor": 1.5, "plus_mm": 2.0}]
    return rows, issues


def solid_rivets(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 867 half round head rivets (table 6-2-12, vision transcription of the rotated page): head
    dk, k, R and the lengths of the l series within the printed range; d 2..10 are commercial sizes."""
    rows, issues = [], []
    for page, t in _ocr_tables(["6-2-12"]):
        series, _ = _series(next(n for n in t["notes"] if n.startswith("l 系列")).split(":", 1)[1])
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            d = float(c["d 公称"].strip("()"))
            span = _span(c["GB/T 867 l"])
            r = {"designation": f"{d:g}", "d": d, "avoid": c["d 公称"].startswith("("), "commercial": 2 <= d <= 10,
                 "dk": _txt(c["GB/T 867 dk max"]), "k": _txt(c["GB/T 867 k max"]), "R": _txt(c["GB/T 867 R≈"]), "r": _txt(c["r"]),
                 "lengths": [l for l in series if span and span[0] <= l <= span[1]]}
            if not (span and r["lengths"] and r["lengths"][0] == span[0] and r["lengths"][-1] == span[1] and d < r["dk"] and r["k"] < r["dk"] / 2 + 1e-9):
                r["status"] = "unverified"
                issues.append(f"p{page} d {d:g}: d < dk, k <= dk/2 and a length range on the l series do not hold")
            rows.append(r)
    return rows, issues


def blind_rivets(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 12618.1 open end blind rivets with dome head (table 6-2-16, vision transcription): body d,
    head dk and k, mandrel dm and p, blind side length b = l_max + x, hole, the recommended grip range for
    every length, and the grade 10 / 11 shear and tensile loads."""
    rows, issues = [], []
    tables = [t for _, t in _ocr_tables(["6-2-16"])]
    body, grip, loads = tables
    groups = [c.removeprefix("d=").split(", ") for c in grip["columns"][2:]]
    load = {r[0]: [num(x) for x in r[1:]] for r in loads["rows"]}
    for raw in body["rows"]:
        c = dict(zip(body["columns"], raw))
        size = c["d 公称"]
        d = float(size)
        g = next(i for i, grp in enumerate(groups) if size in grp)
        cells = [(num(gr[0]), num(gr[1]), _span(gr[2 + g])) for gr in grip["rows"]]
        hole_max, hole_min = (num(x) for x in c["铆钉孔直径(最大/最小)"].split("/"))
        r = {"designation": f"{d:g}", "d": d, "d_max": num(c["d max"]), "d_min": num(c["d min"]), "dk_max": num(c["dk max"]), "dk_min": num(c["dk min"]),
             "k_max": num(c["k max"]), "dm_max": num(c["钉芯 dm max"]), "p_min": num(c["钉芯 p min"]),
             "b_extra": num(c["盲区长度 b max"].removeprefix("l_max+")), "hole_max": hole_max, "hole_min": hole_min,
             "lengths": [l for l, _, sp in cells if sp], "l_max": [lm for _, lm, sp in cells if sp], "grip": [list(sp) for _, _, sp in cells if sp],
             "shear_10_N": load[size][0], "tensile_10_N": load[size][1], "shear_11_N": load[size][2], "tensile_11_N": load[size][3],
             "mandrel_break_max_N": load[size][4], "countersunk_12617": d not in (6.0, 6.4)}
        ok = (abs(r["d_max"] - (d + 0.08)) < 1e-6 and abs(r["d_min"] - (d - 0.15)) < 1e-6 and abs(r["dk_max"] - round(2.1 * d, 1)) <= 0.05
              and -0.05 <= r["k_max"] - 0.415 * d < 0.1 and r["d_max"] < r["hole_min"] < r["hole_max"] and r["dm_max"] < d
              and all(lo < hi <= l for l, (lo, hi) in zip(r["lengths"], r["grip"])) and r["grip"] == sorted(r["grip"]))
        if not ok:
            r["status"] = "unverified"
            issues.append(f"d {d:g}: note 3 (d +0.08/-0.15, dk 2.1d, k 0.415d rounded up to 0.1), d < hole, grip below l and rising do not hold")
        rows.append(r)
    return rows, issues


SPECS += [
    {"id": "GB/T 152.1", "year": 1988, "iso": None, "key": "designation", "vol": 2, "pages": [218],
     "description_zh": "铆钉用通孔直径（GB/T 152.1）：按铆钉公称直径 d 给出精装配（d 0.6~16）和粗装配（d 10~36）的钉孔直径 d0。实心铆钉连接的钉孔尺寸。",
     "description_en": "Rivet holes (GB/T 152.1): hole diameter d0 for fine assembly (d 0.6..16) and coarse assembly (d 10..36) by nominal rivet diameter d. The hole size of solid rivet joints.",
     "title": "Rivets - Clearance holes", "title_zh": "铆钉用通孔直径", "family": "riveted_lap", "table": "铆钉用通孔直径（表 6-2-4，摘自 GB/T 152.1—1988）",
     "columns": {"designation": "rivet diameter d", "d": "rivet diameter, mm", "d0_fine": "hole for fine assembly, mm", "d0_coarse": "hole for coarse assembly, mm"},
     "extract": rivet_holes},
    {**_OCR, "id": "Rivet spacing", "year": 1988, "iso": None, "pages": [217],
     "description_zh": "铆钉孔间距（GB/T 152.1，表 6-2-2）：间距 t 与边距 e1（平行于载荷）、e2（垂直于载荷，切割边/轧制边）的最小与最大允许值，按钉孔直径 d0 与较薄板厚 δ 的倍数给出（最大值取两者小值）；另含表注 3 对有色金属或异种材料铆缝的推荐（d = 1.5δ+2，t = (2.5~3)d，e1 ≥ d，e2 ≥ (1.8~2)d）。用于铆缝排列的校核。",
     "description_en": "Rivet pitch and edge distances (GB/T 152.1, table 6-2-2): minimum and maximum pitch t and edge distances e1 (along the load) and e2 (across the load, sheared or rolled edge) as multiples of the hole d0 and of the thinner plate δ (the maximum is the smaller of the two), plus note 3's recommendation for non-ferrous or mixed materials (d = 1.5δ + 2, t = (2.5..3)d, e1 >= d, e2 >= (1.8..2)d). Used to check rivet layouts.",
     "title": "Rivets - Pitch and edge distances", "title_zh": "铆钉孔间距", "family": "riveted_lap", "table": "铆钉孔间距（表 6-2-2，摘自 GB/T 152.1—1988）",
     "columns": {"designation": "rule", "basis": "the diameter the multiples refer to: d0 (hole) or d (rivet); δ for the diameter rule",
                 "min_chain": "minimum, chain rows, multiple of the basis", "min_staggered": "minimum, staggered rows, multiple of the basis",
                 "max_d0": "maximum, multiple of d0", "max_delta": "maximum, multiple of the thinner plate δ (the smaller maximum applies)",
                 "recommended_max": "upper end of note 3's recommended range, multiple of d", "factor": "d = factor δ + plus_mm", "plus_mm": "mm"},
     "extract": rivet_spacing},
    {**_OCR, "id": "GB/T 867", "year": 1986, "iso": None, "pages": [225],
     "description_zh": "半圆头铆钉（GB/T 867）：按公称直径 d 给出头部直径 dk、头高 k、球半径 R、过渡圆角 r 与 l 系列中的长度；d = 2~10 为商品规格。冷铆实心铆钉，钉孔按 GB/T 152.1，长度按 l = ∑δ + 1.4d（有色金属）或 1.12∑δ + 1.4d（钢）。",
     "description_en": "Half round head rivets (GB/T 867): head diameter dk, head height k, head radius R, fillet r and the lengths of the l series by nominal diameter d; d 2..10 are commercial sizes. Cold driven solid rivets; holes after GB/T 152.1, length l = Σδ + 1.4d (non-ferrous) or 1.12Σδ + 1.4d (steel).",
     "title": "Half round head rivets", "title_zh": "半圆头铆钉", "family": "riveted_lap", "table": "半圆头铆钉、沉头铆钉（表 6-2-12，摘自 GB/T 867、GB/T 869—1986）",
     "columns": {"designation": "nominal diameter d", "d": "shank diameter, mm", "avoid": "printed in brackets", "commercial": "commercial size (note 1)",
                 "dk": "head diameter max, mm", "k": "head height max, mm", "R": "head radius, mm", "r": "fillet under the head max, mm",
                 "lengths": "lengths of the l series within the printed range, mm"},
     "extract": solid_rivets},
    {**_OCR, "id": "GB/T 12618.1", "year": 2006, "iso": "ISO 15977", "pages": [228],
     "description_zh": "开口型平圆头抽芯铆钉（GB/T 12618.1，10、11 级铝合金钉体，钢钉芯）：按公称直径给出钉体 d、头部 dk 和 k、钉芯 dm 和 p、盲区长度 b、铆钉孔直径、每个长度的推荐铆接范围（铆接厚度），以及剪切、拉力和钉芯断裂载荷。用于薄板单面铆接的选型与校核。GB/T 12617.1 开口型沉头抽芯铆钉同表（无 d 6、6.4）。",
     "description_en": "Open end blind rivets with dome head (GB/T 12618.1, aluminium alloy body grades 10 and 11, steel mandrel): body d, head dk and k, mandrel dm and p, blind side length b, rivet hole, the recommended grip range for every length, and shear, tensile and mandrel break loads by nominal diameter. Used to choose and check one-side riveting of sheets. GB/T 12617.1 countersunk blind rivets share the table (no d 6, 6.4).",
     "title": "Open end blind rivets with break pull mandrel and protruding head", "title_zh": "开口型平圆头抽芯铆钉", "family": "riveted_lap",
     "table": "开口型沉头抽芯铆钉、开口型平圆头抽芯铆钉（表 6-2-16，摘自 GB/T 12617.1、GB/T 12618.1—2006）",
     "columns": {"designation": "nominal diameter d", "d": "nominal diameter, mm", "d_max": "body diameter max, mm", "d_min": "body diameter min, mm",
                 "dk_max": "head diameter max, mm", "dk_min": "head diameter min, mm", "k_max": "head height max, mm", "dm_max": "mandrel diameter max, mm",
                 "p_min": "mandrel length min, mm", "b_extra": "blind side length b max = l_max + b_extra, mm", "hole_max": "rivet hole max, mm", "hole_min": "rivet hole min, mm",
                 "lengths": "nominal lengths l (= min), mm", "l_max": "l max for each length, mm", "grip": "recommended grip [min, max] for each length, mm",
                 "shear_10_N": "grade 10 shear load min, N", "tensile_10_N": "grade 10 tensile load min, N", "shear_11_N": "grade 11 shear load min, N",
                 "tensile_11_N": "grade 11 tensile load min, N", "mandrel_break_max_N": "mandrel break load max, N", "countersunk_12617": "GB/T 12617.1 has this size (note 1)"},
     "extract": blind_rivets},
]


def _deviation_tables(tables: list[str]) -> dict[str, list[list[float]]]:
    """Limit deviation tables of GB/T 1800.2 (handbook vol. 1, 2.6): a header row names the deviation
    letters (a letter covers the columns up to the next one), the next row the grades; data rows are
    'over, to' then [upper, lower] per column. Deviations are in µm; columns at or right of a 'mm'
    unit cell (the H table from IT12 on) are converted. Returns zone -> [[over, to, upper, lower], ...]."""
    out: dict[str, list[list[float]]] = {}
    for table in tables:
        letters: dict[int, str] = {}
        grades: dict[int, str] = {}
        mm_from = None
        for r in _inventory_rows(table):
            first = _cell(r, 0)
            if first.startswith("公称尺寸"):
                starts = [i for i in range(len(r)) if _cell(r, i).startswith("公称尺寸")]
                letters, cur = {}, None
                for i in range(len(r)):
                    if i in starts:
                        cur = None
                    elif re.fullmatch(r"[A-Za-z]{1,2}", _cell(r, i)):
                        cur = _cell(r, i)
                    if cur:
                        letters[i] = cur
                mm_from, grades = None, {}
                continue
            if first in ("", "大于") and not grades and any(_cell(r, i).isdigit() for i in letters):
                grades = {i: _cell(r, i) for i in letters if _cell(r, i).isdigit()}
                continue
            mm = [i for i in range(len(r)) if _cell(r, i) == "mm"]
            if mm:
                mm_from = mm[0]
                continue
            for i, g in grades.items():
                left = max(k for k in range(i) if k not in letters)
                over, to = _cell(r, left - 1), _cell(r, left)
                if not re.fullmatch(r"\d+", to) or not re.fullmatch(r"—|\d+", over) or len(r[i]) != 2:
                    continue
                try:
                    up, lo = (float(x.replace("−", "-")) for x in r[i])
                except ValueError:
                    continue
                scale = 1000.0 if mm_from is not None and i >= mm_from else 1.0
                out.setdefault(f"{letters[i]}{g}", []).append([0.0 if over == "—" else float(over), float(to), up * scale, lo * scale])
    return out


def limit_deviations(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 1800.2 limit deviations of hole H and shafts a..u (handbook tables 2-2-16, 2-2-27..2-2-31,
    2-2-34..2-2-39), one row per tolerance zone with its size ranges. Shaft h (tables 2-2-32/33 are not
    in the inventory) is derived from GB/T 1800.1: es = 0, ei = -IT (the definition of h; labelled).
    Every range is checked: upper - lower equals the GB/T 1800.1 IT value of its grade."""
    import json

    it = json.loads((Path(__file__).resolve().parents[2] / "forgespec_geo" / "data" / "library" / "L1" / "gb-t-1800.1.json").read_text(encoding="utf-8"))["rows"]

    def it_um(over: float, to: float, grade: str) -> float | None:
        row = next((x for x in it if x["over_mm"] <= over and to <= x["to_mm"]), None)
        return row.get(f"IT{grade}_um") if row else None

    zones = _deviation_tables(["2-2-16", "2-2-27", "2-2-28", "2-2-29", "2-2-30", "2-2-31", "2-2-34", "2-2-35", "2-2-36", "2-2-37", "2-2-38", "2-2-39"])
    for g in range(1, 19):
        zones[f"h{g}"] = [[x["over_mm"], x["to_mm"], 0.0, -x[f"IT{g}_um"]] for x in it if x.get(f"IT{g}_um") is not None and x["to_mm"] <= 3150]
    rows, issues = [], []
    for zone in sorted(zones, key=lambda z: (z[0].islower(), z.rstrip("0123456789"), int(re.sub(r"\D", "", z)))):
        m = re.fullmatch(r"([A-Za-z]+)(\d+)", zone)
        ranges = sorted(zones[zone])
        bad = [f"{o:g}-{t:g}" for o, t, up, lo in ranges if it_um(o, t, m.group(2)) is None or abs((up - lo) - it_um(o, t, m.group(2))) > 1e-6]
        r = {"designation": zone, "letter": m.group(1), "grade": int(m.group(2)), "kind": "hole" if zone[0].isupper() else "shaft",
             "derived": zone[0] == "h", "ranges": ranges}
        if bad:
            r["status"] = "unverified"
            issues.append(f"{zone}: upper - lower != IT{m.group(2)} for {', '.join(bad[:4])} as printed (checked on the page image: a 1 µm misprint)")
        rows.append(r)
    return rows, issues


SPECS += [
    {"id": "GB/T 1800.2", "year": 2009, "iso": "ISO 286-2", "key": "designation", "vol": 1, "pages": [976, 989, 990, 991, 992, 993, 997, 998, 999, 1000, 1001, 1002],
     "description_zh": "孔与轴的极限偏差（GB/T 1800.2）：按公差带代号（孔 H，轴 a~u）给出各公称尺寸段的上、下极限偏差（µm）。轴 h 由 GB/T 1800.1 标准公差推得（es = 0，ei = −IT）。用于计算配合的极限间隙或过盈（间隙配合、过渡配合、过盈配合）。",
     "description_en": "Limit deviations of holes and shafts (GB/T 1800.2): upper and lower deviations (µm) per nominal size range for tolerance zones of hole H and shafts a..u. Shaft h is derived from the GB/T 1800.1 standard tolerances (es = 0, ei = -IT). Used to compute the limit clearances or interferences of a fit (clearance, transition, interference).",
     "title": "Limits and fits - Limit deviations of holes and shafts", "title_zh": "孔与轴的极限偏差", "family": "fitted_pair",
     "table": "孔与轴的极限偏差数值（表 2-2-16、2-2-27~2-2-31、2-2-34~2-2-39，摘自 GB/T 1800.2—2009）",
     "columns": {"designation": "tolerance zone, e.g. H7, s6", "letter": "fundamental deviation", "grade": "IT grade", "kind": "hole or shaft",
                 "derived": "h zones derived from GB/T 1800.1 (es = 0, ei = -IT)", "ranges": "[over mm, to mm, upper µm, lower µm] per size range"},
     "extract": limit_deviations},
]


def rect_splines(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 1144 rectangular splines (table 6-3-40, vision transcription): one row per size of the light
    and medium series with N, minor d, major D, key width B, chamfer C, fillet r and the reference d1, a."""
    rows, issues = [], []
    for page, t in _ocr_tables(["6-3-40"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            for series, zh in (("light", "轻系列"), ("medium", "中系列")):
                spec_ = c[f"{zh} 规格 N×d×D×B"]
                if spec_ == "—":
                    continue
                n, d, D, B = (float(x) for x in spec_.split("×"))
                r = {"designation": spec_.replace("×", "x"), "series": series, "N": int(n), "d": d, "D": D, "B": B,
                     "C": num(c[f"{zh} C"]), "r": num(c[f"{zh} r"]), "d1_min": _txt(c[f"{zh} d1(最小)"]), "a_min": _txt(c[f"{zh} a(最小)"])}
                ok = (d == float(c["小径 d"]) and d < D and B < d and r["r"] < r["C"] and n in (6, 8, 10)
                      and (r["d1_min"] is None or r["d1_min"] < d) and n * B < math.pi * d)
                if not ok:
                    r["status"] = "unverified"
                    issues.append(f"p{page} {spec_}: d < D, B < d, r < C, N in 6/8/10, d1 < d and N B < pi d do not hold")
                rows.append(r)
    return rows, issues


def spline_tolerances(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 1144 tolerance zones (table 6-3-43, vision transcription) by use and assembly type."""
    uses = {"一般用": "general", "精密传动用": "precision"}
    types = {"滑动": "sliding", "紧滑动": "close_sliding", "固定": "fixed"}
    rows, issues = [], []
    for page, t in _ocr_tables(["6-3-43"]):
        for raw in t["rows"]:
            c = dict(zip(t["columns"], raw))
            key = f"{uses[c['用途']]}/{types[c['装配型式']]}" + ("" if c["用途"] == "一般用" else f"/{c['内花键 d']}")
            r = {"designation": key, "use": uses[c["用途"]], "fit_type": types[c["装配型式"]], "hole_d": c["内花键 d"], "hole_D": c["内花键 D"],
                 "hole_B": c["内花键 B 拉削后不热处理"].split(",")[-1], "hole_B_hardened": c["内花键 B 拉削后热处理"].split(",")[-1],
                 "shaft_d": c["外花键 d"], "shaft_D": c["外花键 D"], "shaft_B": c["外花键 B"]}
            if not (r["hole_d"][0] == "H" and r["shaft_d"][0] in "fgh" and r["shaft_D"] == "a11"):
                r["status"] = "unverified"
                issues.append(f"{key}: hole H, shaft f/g/h and D a11 do not hold")
            rows.append(r)
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 1144", "year": 2001, "iso": "ISO 14", "pages": [278],
     "description_zh": "矩形花键基本尺寸系列（GB/T 1144，小径定心）：轻系列与中系列的规格 N×d×D×B（键数、小径、大径、键宽）、倒角 C、圆角 r 和参考尺寸 d1、a。用于花键轴与花键毂的建模和标记。",
     "description_en": "Rectangular splines (GB/T 1144, minor diameter centring): light and medium series sizes N x d x D x B (keys, minor diameter, major diameter, key width), chamfer C, fillet r and the reference d1 and a. Used to model and designate spline shafts and hubs.",
     "title": "Straight-sided splines - Dimensions", "title_zh": "矩形花键基本尺寸系列", "family": "spline_joint",
     "table": "矩形花键基本尺寸系列（表 6-3-40，摘自 GB/T 1144—2001）",
     "columns": {"designation": "N x d x D x B, e.g. 6x26x30x6", "series": "light or medium", "N": "number of keys", "d": "minor diameter, mm", "D": "major diameter, mm",
                 "B": "key width, mm", "C": "chamfer, mm", "r": "fillet, mm", "d1_min": "reference d1 min, mm", "a_min": "reference a min, mm"},
     "extract": rect_splines},
    {**_OCR, "id": "GB/T 1144 tolerances", "year": 2001, "iso": None, "pages": [280],
     "description_zh": "矩形花键的尺寸公差带（GB/T 1144，表 6-3-43）：一般用与精密传动用的内、外花键小径 d、大径 D、键（槽）宽 B 的公差带，按装配型式（滑动、紧滑动、固定）。用于花键副的配合标记和间隙计算。",
     "description_en": "Tolerance zones of rectangular splines (GB/T 1144, table 6-3-43): zones of the minor diameter d, major diameter D and key (slot) width B of hub and shaft for general and precision use by assembly type (sliding, close sliding, fixed). Used for the spline pair's fit designation and clearances.",
     "title": "Straight-sided splines - Tolerance zones", "title_zh": "矩形花键的尺寸公差带", "family": "spline_joint",
     "table": "矩形花键的尺寸公差带和表面粗糙度 Ra（表 6-3-43）",
     "columns": {"designation": "use/fit_type[/hub d zone]", "use": "general or precision", "fit_type": "sliding, close_sliding or fixed", "hole_d": "hub minor diameter zone",
                 "hole_D": "hub major diameter zone", "hole_B": "hub slot width zone, broached and not heat treated (precision: H9 unless the key side clearance is controlled, note 1)",
                 "hole_B_hardened": "hub slot width zone after heat treatment", "shaft_d": "shaft minor diameter zone", "shaft_D": "shaft major diameter zone", "shaft_B": "shaft key width zone"},
     "extract": spline_tolerances},
]


def lip_seals(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 13871.1 rotary shaft lip seals (table 11-5-18, vision transcription): seal d1 x D x b with the
    shaft lead-in (d1 - d2 max) and housing bore depth a, chamfer c and corner radius r. The bore depth
    exceeds the seal width by 0.9 mm up to b 10 and by 1.2 mm from b 12, which every row must show."""
    rows, issues = [], []
    for page, t in _ocr_tables(["11-5-18"]):
        for raw in t["rows"]:
            d1_txt, D, b, lead, a, c, r_max = raw
            d1 = float(d1_txt.strip("()"))
            c_lo, c_hi = _range(c)
            r = {"designation": f"{d1:g}x{float(D):g}x{float(b):g}", "d1": d1, "D": float(D), "b": float(b),
                 "avoid": d1_txt.startswith("("), "lead_in_max": float(lead), "a_min": float(a), "c_min": c_lo, "c_max": c_hi, "r_max": float(r_max)}
            extra = r["a_min"] - r["b"]
            if not (d1 < r["D"] and r["b"] in (7, 8, 10, 12, 15, 20) and abs(extra - (0.9 if r["b"] <= 10 else 1.2)) < 1e-6 and r["lead_in_max"] < r["D"] - d1):
                r["status"] = "unverified"
                issues.append(f"p{page} {r['designation']}: d1 < D, b in the series, a = b + 0.9 (b <= 10) or b + 1.2 and lead-in < D - d1 do not hold")
            rows.append(r)
    prev = None
    for r in rows:
        if prev and (r["d1"] < prev["d1"] or r["b"] < prev["b"] or r["lead_in_max"] < prev["lead_in_max"]):
            issues.append(f"{r['designation']}: d1, b and d1 - d2 must not fall along the table")
        prev = r
    return rows, issues


def felt_rings(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Felt ring seals and their grooves (table 11-5-3, vision transcription), keyed by shaft d. The ring
    (D, d1, B) is squeezed into the groove (D0, d0, b): every row must show D - D0 and B - b of 1 or 2 mm,
    d - d1 of 1 or 2 mm (the ring grips the shaft) and d0 - d of 1 to 3 mm (the cap clears it)."""
    rows, issues = [], []
    for page, t in _ocr_tables(["11-5-3"]):
        for raw in t["rows"]:
            d, D, d1, B, mass, D0, d0, b, steel, iron = raw
            r = {"designation": f"{float(d):g}", "d": float(d), "D": float(D), "d1": float(d1), "B": float(B), "mass_kg": float(mass),
                 "D0": float(D0), "d0": float(d0), "b": float(b), "delta_steel_min": num(steel), "delta_cast_iron_min": num(iron)}
            if not (1 <= r["D"] - r["D0"] <= 2 and 1 <= r["B"] - r["b"] <= 2 and 1 <= r["d"] - r["d1"] <= 2 and 1 <= r["d0"] - r["d"] <= 3):
                r["status"] = "unverified"
                issues.append(f"p{page} d {d}: D - D0, B - b, d - d1 in 1..2 and d0 - d in 1..3 do not hold"
                              + (f" (d - d1 = {r['d'] - r['d1']:g} where every other row has 1 or 2: a misprinted d1)" if r["d"] - r["d1"] > 2 else ""))
            rows.append(r)
    return rows, issues


def labyrinth_grooves(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/ZQ 4245 labyrinth grooves (table 11-4-15, vision transcription) by shaft range: groove radius R,
    pitch t, slot width b; bore d1 = d + 1 and length a_min = n t + R are formulas of every row. The
    printed pitch is three groove radii in every row."""
    rows, issues = [], []
    for page, t in _ocr_tables(["11-4-15"]):
        for raw in t["rows"]:
            rng, R, pitch, b, *_ = raw
            m = re.fullmatch(r">?(\d+)(?:~(\d+))?", rng)
            over = float(m.group(1)) if rng.startswith(">") else None
            lo = float(m.group(1))
            r = {"designation": rng, "d_min": lo if over is None else None, "d_over": over, "d_to": float(m.group(2)) if m.group(2) else None,
                 "R": float(R), "t": float(pitch), "b": float(b), "n_min": 2, "n_max": 4, "n_usual": 3}
            if abs(r["t"] - 3 * r["R"]) > 1e-6:
                r["status"] = "unverified"
                issues.append(f"p{page} {rng}: t = 3R does not hold")
            rows.append(r)
    return rows, issues


def cap_flanges(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Bearing housing boss face sizes (table 17-1-10, vision transcription) by housing bore D: cap bolt
    circle D1, boss face D2, cap bolt d4 and count n1. Every column must rise with D, and the bolt holes
    must clear the bore and the rim: D1 - D >= 2 d4 and D2 - D1 >= 1.8 d4."""
    rows, issues = [], []
    prev = None
    for page, t in _ocr_tables(["17-1-10"]):
        for D, D1, D2, d4, n in t["rows"]:
            r = {"designation": f"{float(D):g}", "D": float(D), "D1": float(D1), "D2": float(D2), "d4": d4, "n1": int(n)}
            size = float(d4[1:])
            ok = r["D1"] - r["D"] >= 2 * size and r["D2"] - r["D1"] >= 1.8 * size
            if prev and not (r["D"] > prev["D"] and r["D1"] > prev["D1"] and r["D2"] > prev["D2"] and size >= float(prev["d4"][1:]) and r["n1"] >= prev["n1"]):
                ok = False
            if not ok:
                r["status"] = "unverified"
                issues.append(f"p{page} D {D}: D1 - D >= 2 d4, D2 - D1 >= 1.8 d4 and rising columns do not hold")
            rows.append(r)
            prev = r
    return rows, issues


_SEAL_OCR = {**_OCR, "vol": 3}
SPECS += [
    {**_SEAL_OCR, "id": "GB/T 13871.1", "year": 2007, "iso": None, "pages": [416, 417],
     "description_zh": "密封元件为弹性体材料的旋转轴唇形密封圈（油封）基本尺寸（GB/T 13871.1）：密封圈内径 d1（与轴公称直径相同）、外径 D、宽度 b，轴导入倒角的直径差 d1−d2，腔体内孔深度 a、倒角长 c 和圆角 r。按“d1×D×b”查，括号内的为国内补充规格。用于轴承透盖、箱体孔内的油封选型和孔深校核（工作压力 ≤ 0.05 MPa）。",
     "description_en": "Rotary shaft lip seals with elastomeric sealing elements (GB/T 13871.1): seal bore d1 (the shaft's nominal diameter), outside diameter D and width b, the shaft lead-in diameter difference d1 - d2, and the housing bore depth a, chamfer c and corner radius r, keyed by d1 x D x b; sizes in brackets are domestic additions. Used to choose the seal of a through end cap or housing bore and check the bore depth (pressure up to 0.05 MPa).",
     "title": "Rotary shaft lip-type seals incorporating elastomeric sealing elements - Nominal dimensions and tolerances", "title_zh": "旋转轴唇形密封圈 基本尺寸",
     "family": "lip_seal", "table": "旋转轴唇形密封圈基本尺寸（表 11-5-18，摘自 GB/T 13871.1—2007）",
     "columns": {"designation": "d1 x D x b, e.g. 40x62x8", "d1": "seal bore = nominal shaft diameter, mm", "D": "outside diameter = housing bore, mm", "b": "width, mm",
                 "avoid": "printed in brackets: a domestic addition (note 1)", "lead_in_max": "shaft lead-in d1 - d2 max, mm (also the minimum radius of a rounded lead-in, note 5)",
                 "a_min": "housing bore depth min, mm", "c_min": "housing bore chamfer length min, mm", "c_max": "housing bore chamfer length max, mm", "r_max": "housing bore corner radius max, mm"},
     "extract": lip_seals},
    {**_SEAL_OCR, "id": "Felt ring seal", "no_standard": True, "year": None, "iso": None, "pages": [385],
     "description_zh": "毡圈油封及槽尺寸（表 11-5-3）：按轴径 d（f9）给出毡圈外径 D、内径 d1、宽度 B 和质量，以及端盖梯形槽的 D0、d0、b 和槽处最小壁厚 δ（钢、铸铁端盖）。毡圈压入槽中，外径和宽度比槽大 1~2 mm，内径比轴小 1~2 mm。用于线速度小于 5 m/s 的脂润滑轴承端盖密封。手册该表未注明标准号。",
     "description_en": "Felt ring seals and grooves (table 11-5-3): by shaft diameter d (f9), the felt ring's outside diameter D, bore d1, width B and mass, and the cap's trapezoidal groove D0, d0, b with the minimum wall δ at the groove for steel and cast iron caps. The ring is squeezed into the groove: D and B 1-2 mm over the groove, d1 1-2 mm under the shaft. For end caps of grease-lubricated bearings below 5 m/s. The handbook prints no standard number for the table.",
     "title": "Felt ring seals and grooves", "title_zh": "毡圈油封及槽", "family": "seal_end_cap", "table": "毡圈油封及槽尺寸（表 11-5-3）",
     "columns": {"designation": "shaft diameter d", "d": "shaft diameter (f9), mm", "D": "ring outside diameter, mm", "d1": "ring bore, mm", "B": "ring width, mm", "mass_kg": "ring mass, kg",
                 "D0": "groove outside diameter (+0.5/0), mm", "d0": "cap bore at the groove (+0.1/0), mm", "b": "groove width at D0, mm (flanks 14° included, opening toward the shaft)",
                 "delta_steel_min": "minimum cap wall δ at the groove, steel cap, mm (not printed for d 25..40)", "delta_cast_iron_min": "the same for a cast iron cap, mm"},
     "extract": felt_rings},
    {**_SEAL_OCR, "id": "JB/ZQ 4245", "year": 2006, "iso": None, "pages": [299],
     "description_zh": "迷宫式密封槽（JB/ZQ 4245）：按轴径范围给出槽底圆半径 R、槽距 t、回油槽宽 b；端盖孔径 d1 = d + 1，迷宫段长度 a ≥ nt + R，槽数 n 一般 2~4、常用 3。用于轴承透盖的非接触迷宫密封。",
     "description_en": "Labyrinth seal grooves (JB/ZQ 4245): by shaft range, groove bottom radius R, pitch t and oil return slot width b; cap bore d1 = d + 1, labyrinth length a >= n t + R, n usually 2 to 4, commonly 3. For non-contact labyrinth seals in through end caps.",
     "title": "Labyrinth seal grooves", "title_zh": "迷宫式密封槽", "family": "seal_end_cap", "key": "designation",
     "table": "迷宫式密封槽（表 11-4-15，摘自 JB/ZQ 4245—2006）",
     "columns": {"designation": "shaft range as printed", "d_min": "shaft diameter from, mm (first row)", "d_over": "shaft diameter over, mm", "d_to": "shaft diameter up to, mm (null: no upper limit)",
                 "R": "groove radius, mm", "t": "groove pitch, mm", "b": "oil return slot width, mm", "n_min": "fewest grooves", "n_max": "most grooves", "n_usual": "usual number of grooves"},
     "extract": labyrinth_grooves},
    {**_SEAL_OCR, "id": "Bearing cap flange", "no_standard": True, "year": None, "iso": None, "vol": 4, "pages": [129],
     "description_zh": "轴承座凸缘端面尺寸（表 17-1-10）：按轴承座孔径（轴承外径）D 给出轴承盖螺栓分布圆 D1、轴承座凸缘端面直径 D2、轴承盖螺栓 d4 及其数目 n1。减速器箱体表 17-1-5 规定轴承盖螺栓和分布圆按此表选取。",
     "description_en": "Bearing housing boss faces (table 17-1-10): by housing bore (bearing outside diameter) D, the bearing cap bolt circle D1, the boss face diameter D2, the cap bolt d4 and its count n1. Gearbox table 17-1-5 takes the cap bolts and bolt circle from this table.",
     "title": "Bearing housing boss face and cap bolts", "title_zh": "轴承座凸缘端面尺寸", "family": "seal_end_cap", "table": "轴承座凸缘端面尺寸（表 17-1-10）",
     "columns": {"designation": "housing bore D", "D": "housing bore = bearing outside diameter, mm", "D1": "cap bolt circle, mm", "D2": "boss face diameter, mm", "d4": "cap bolt thread", "n1": "number of cap bolts"},
     "extract": cap_flanges},
]


def _thread_key(text: str) -> str:
    return text.replace("×", "x").replace(" ", "")


def _ocr_rows(caption: str, standard: str | None):
    """(page, column -> cell) of the transcribed tables with this caption and printed standard."""
    for page, t in _ocr_tables([caption]):
        if t.get("standard") == standard:
            for raw in t["rows"]:
                yield page, dict(zip(t["columns"], raw))


def _metric(thread: str) -> tuple[float, float] | None:
    m = re.fullmatch(r"M(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)", thread)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _flag(r: dict, ok: bool, issues: list[str], what: str) -> dict:
    if not ok:
        r["status"] = "unverified"
        issues.append(f"{r['designation']}: {what} does not hold")
    return r


def grease_nipples(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 7940.1 straight grease nipples (table 11-1-2, vision transcription): h1 < h < H and the
    hexagon S over the thread."""
    rows, issues = [], []
    for _, c in _ocr_rows("11-1-2", "JB/T 7940.1—1995"):
        r = {"designation": _thread_key(c["d"]), "d": _thread_key(c["d"]), "H": float(c["H"]), "h": float(c["h"]), "h1": float(c["h1"]),
             "S": float(c["S 基本尺寸"]), "ball": float(c["钢球"])}
        size = float(re.match(r"M(\d+)", r["d"]).group(1))
        rows.append(_flag(r, r["h1"] < r["h"] < r["H"] and r["S"] > size, issues, "h1 < h < H and S > d"))
    return rows, issues


def oil_cups(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 7940.3 screw-cap oil cups (table 11-1-2, vision transcription) keyed by minimum capacity.
    Every row must show H < h, Lmax >= h + l (the cap unscrewed stays over the thread), S under the cap
    and D rising with the capacity."""
    rows, issues = [], []
    prev = None
    for _, c in _ocr_rows("11-1-2", "JB/T 7940.3—1995"):
        r = {"designation": c["最小容量/cm3"], "capacity_cm3": float(c["最小容量/cm3"]), "d": _thread_key(c["d"]), "l": float(c["l"]),
             "H": float(c["H"]), "h": float(c["h"]), "h1": float(c["h1"]), "d1": float(c["d1"]), "D_A": num(c["D A 型"]),
             "D_B": float(c["D B 型"]), "L_max": float(c["Lmax"]), "S": float(c["S 基本尺寸"])}
        ok = r["H"] < r["h"] and r["L_max"] >= r["h"] + r["l"] and r["S"] < min(x for x in (r["D_A"], r["D_B"]) if x)
        if prev:
            ok = ok and r["capacity_cm3"] > prev["capacity_cm3"] and r["D_B"] >= prev["D_B"]
        rows.append(_flag(r, ok, issues, "H < h, Lmax >= h + l, S < D and rising capacity and D"))
        prev = r
    return rows, issues


def press_gauges(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 7941.1 press-fit round oil gauges (table 11-1-5, vision transcription) keyed by sight hole d:
    d <= d1 < d2 < d3 < D (window, fitted spigot, steps, head) and H < H1 on every row."""
    rows, issues = [], []
    for _, c in _ocr_rows("11-1-5", "JB/T 7941.1—1995"):
        r = {"designation": c["视孔 d"], "d": float(c["视孔 d"]), "D": float(c["D"]), "d1": float(c["d1"]), "d2": float(c["d2"]), "d3": float(c["d3"]),
             "H": float(c["H"]), "H1": float(c["H1"]), "o_ring": None if c["O 形圈"] == "—" else c["O 形圈"].replace("×", "x")}
        ok = r["d"] <= r["d1"] < r["d2"] < r["d3"] < r["D"] and r["H"] < r["H1"]
        rows.append(_flag(r, ok, issues, f"d <= d1 < d2 < d3 < D (d3 {r['d3']:g}, D {r['D']:g}) and H < H1"))
    return rows, issues


def screw_gauges(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 7941.2 screw-in round oil gauges (table 11-1-5, vision transcription) keyed by sight hole d:
    window d < d1 < thread d0 < hexagon S < head D and h < H on every row."""
    rows, issues = [], []
    for _, c in _ocr_rows("11-1-5", "JB/T 7941.2—1995"):
        thread = _thread_key(c["d0"])
        r = {"designation": c["视孔 d"], "d": float(c["视孔 d"]), "d0": thread, "D": float(c["D"]), "d1": float(c["d1"]), "S": float(c["S"]),
             "H": float(c["H"]), "H1": num(c["H1"]), "h": float(c["h"]), "engagement_min": 8.0}
        ok = r["d"] < r["d1"] < _metric(thread)[0] < r["S"] < r["D"] and r["h"] < r["H"]
        rows.append(_flag(r, ok, issues, "d < d1 < d0 < S < D and h < H"))
    return rows, issues


def hex_drain_plugs(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Gearbox drain plugs with a hexagon head (table 17-1-15, vision transcription) keyed by pipe thread:
    the across-corners D1 must be 2S/sqrt(3) within 0.1 mm and S < D1 < D (flange)."""
    rows, issues = [], []
    for _, c in _ocr_rows("17-1-15", None):
        r = {"designation": c["d"], "d": c["d"], "D": float(c["D"]), "D1": float(c["D1"]), "S": float(c["S 公称尺寸"]), "h": float(c["h"]),
             "L": float(c["L"]), "b": float(c["b"]), "b1": float(c["b1"]), "C": float(c["C"]), "d1": float(c["d1"]), "mass_kg": float(c["质量/kg"])}
        ok = abs(r["D1"] - 2 * r["S"] / math.sqrt(3)) <= 0.1 and r["S"] < r["D1"] < r["D"] and r["b1"] < r["L"]
        rows.append(_flag(r, ok, issues, "D1 = 2S/sqrt(3) and S < D1 < D"))
    return rows, issues


def socket_plugs(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/ZQ 4444 hexagon socket plugs (table 21-8-93, vision transcription): one row per thread a printed
    row names (fine metric, 2 mm pitch metric, pipe). Metric rows must show the seal groove d3 within
    0..0.35 mm over d, d2 under the minor diameter, the head d1 over d, S under d1, t and l under L."""
    rows, issues = [], []
    for page, c in _ocr_rows("21-8-93", "JB/ZQ 4444—2006"):
        base = {"d1": float(c["d1 h14"]), "d2": float(c["d2 0/-0.2"]), "d3": float(c["d3 0/-0.3"]), "e_min": float(c["e ≥"]), "l": float(c["l ±0.2"]),
                "L": float(c["L ≈"]), "S": float(c["S D12"]), "t_min": float(c["t ≥"]), "W_min": float(c["W ≥"]), "f1": float(c["f1 +0.3/0"]),
                "x": float(c["x"]), "mass_per_1000_kg": float(c["每 1000 件质量/kg"])}
        for col in ("d 米制螺纹", "d 米制螺纹 (2)", "d 管螺纹"):
            if c[col] == "—":
                continue
            key = _thread_key(c[col])
            m = _metric(key)
            r = {"designation": key, "thread": "pipe" if m is None else "metric", "d": m[0] if m else None, "pitch": m[1] if m else None, **base}
            ok = r["l"] < r["L"] and r["t_min"] < r["L"] and r["S"] < r["d1"]
            if m:
                ok = ok and r["d1"] > m[0] and 0 <= r["d3"] - m[0] <= 0.35 + 1e-9 and r["d2"] < m[0] - m[1]
            rows.append(_flag(r, ok, issues, f"p{page}: d < d1, d3 - d in 0..0.35, d2 < d - P, S < d1 and l, t < L"))
    return rows, issues


_LUBE = {**_OCR, "vol": 3}
SPECS += [
    {**_LUBE, "id": "JB/T 7940.1", "year": 1995, "iso": None, "pages": [29],
     "description_zh": "直通式压注油杯（JB/T 7940.1）：按连接螺纹 d（M6、M8×1、M10×1）给出总高 H、h、h1、六角对边 S 和钢球直径。用于脂润滑点的注油嘴。",
     "description_en": "Straight grease nipples (JB/T 7940.1): overall height H, h, h1, hexagon S and ball diameter by thread d (M6, M8x1, M10x1). Grease points.",
     "title": "Straight grease nipples", "title_zh": "直通式压注油杯", "family": "lube_fitting", "table": "油杯基本型式与尺寸（表 11-1-2，摘自 JB/T 7940.1—1995）",
     "columns": {"designation": "thread d", "d": "thread", "H": "overall height, mm", "h": "height above the thread end, mm", "h1": "hexagon top, mm", "S": "hexagon across flats, mm", "ball": "ball diameter (GB/T 308.1), mm"},
     "extract": grease_nipples},
    {**_LUBE, "id": "JB/T 7940.3", "year": 1995, "iso": None, "pages": [29],
     "description_zh": "旋盖式油杯（JB/T 7940.3）：按最小容量（1.5~200 cm³）给出连接螺纹 d 与螺纹长 l、盖高 H、总高 h、六角高 h1、油孔 d1、A 型（滚花盖）和 B 型（六角盖）盖径 D、最大长度 Lmax 与六角对边 S。200 cm³ 只有 B 型。用于脂润滑的轴承座、滑动轴承。",
     "description_en": "Screw-cap grease cups (JB/T 7940.3): by minimum capacity (1.5..200 cm³), thread d and its length l, cap height H, overall height h, hexagon height h1, oil hole d1, cap diameter D for type A (knurled) and B (hexagon), maximum length Lmax and hexagon S. 200 cm³ comes in type B only. For grease-lubricated bearings.",
     "title": "Screw-cap grease cups", "title_zh": "旋盖式油杯", "family": "lube_fitting", "table": "油杯基本型式与尺寸（表 11-1-2，摘自 JB/T 7940.3—1995）",
     "columns": {"designation": "minimum capacity, cm³", "capacity_cm3": "minimum capacity, cm³", "d": "thread", "l": "thread length, mm", "H": "cap height, mm",
                 "h": "height above the seat, mm", "h1": "hexagon height, mm", "d1": "oil hole, mm", "D_A": "cap diameter type A, mm (null: no type A)",
                 "D_B": "cap diameter type B, mm", "L_max": "maximum length with the cap unscrewed, mm", "S": "hexagon across flats, mm"},
     "extract": oil_cups},
    {**_LUBE, "id": "JB/T 7941.1", "year": 1995, "iso": None, "pages": [32],
     "description_zh": "压配式圆形油标（JB/T 7941.1）：按视孔 d 给出外径 D、与 H11 孔配合的 d1、d2、d3、A 型高 H、B 型高 H1 和 A 型用 O 形圈（GB/T 3452.1）。视孔 32 一行印 D 43 而 d3 为 45，未通过校验。",
     "description_en": "Press-fit round oil gauges (JB/T 7941.1): by sight hole d, outside diameter D, d1 fitted in an H11 hole, d2, d3, height H (type A), H1 (type B) and the type A O-ring (GB/T 3452.1). The d 32 row prints D 43 under d3 45 and stays unverified.",
     "title": "Press-fit round oil gauges", "title_zh": "压配式圆形油标", "family": "lube_fitting", "table": "标准油标的类型和尺寸（表 11-1-5，摘自 JB/T 7941.1—1995）",
     "columns": {"designation": "sight hole d", "d": "sight hole, mm", "D": "head diameter, mm", "d1": "fitted diameter (hole H11), mm", "d2": "mm", "d3": "mm",
                 "H": "height type A, mm", "H1": "height type B, mm", "o_ring": "type A O-ring d1 x d2 (GB/T 3452.1)"},
     "extract": press_gauges},
    {**_LUBE, "id": "JB/T 7941.2", "year": 1995, "iso": None, "pages": [33],
     "description_zh": "旋入式圆形油标（JB/T 7941.2）：按视孔 d（10、20、32、50）给出连接螺纹 d0（M16×1.5~M60×2）、头部直径 D、d1、六角对边 S、A 型高 H、B 型高 H1、六角高 h；旋入深度至少 8 mm。手册该栏侧标印作 JB/T 7941.3，标记示例为 JB/T 7941.2。",
     "description_en": "Screw-in round oil gauges (JB/T 7941.2): by sight hole d (10, 20, 32, 50), thread d0 (M16x1.5..M60x2), head diameter D, d1, hexagon S, height H (type A), H1 (type B) and hexagon height h; screwed in at least 8 mm. The handbook's side label reads JB/T 7941.3; its marking example cites JB/T 7941.2.",
     "title": "Screw-in round oil gauges", "title_zh": "旋入式圆形油标", "family": "lube_fitting", "table": "标准油标的类型和尺寸（表 11-1-5，摘自 JB/T 7941.2—1995）",
     "columns": {"designation": "sight hole d", "d": "sight hole, mm", "d0": "thread", "D": "head diameter, mm", "d1": "mm", "S": "hexagon across flats, mm",
                 "H": "height above the seat type A, mm", "H1": "height type B, mm (null: no type B)", "h": "hexagon height, mm", "engagement_min": "minimum screw-in depth (figure: 8 min), mm"},
     "extract": screw_gauges},
    {**_LUBE, "id": "Gearbox drain plug", "no_standard": True, "year": None, "iso": None, "vol": 4, "pages": [131],
     "description_zh": "减速器放油螺塞（表 17-1-15）：按管螺纹 d（G1/2、G1、G1-1/4、G1-3/4）给出凸缘直径 D、六角对角 D1、对边 S、六角高 h、螺纹长 L、b、退刀槽 b1、倒角 C、退刀槽径 d1 与质量；材料 Q235A·F，配皮圈或纸圈（表 11-5-1）。手册该表未注明标准号。",
     "description_en": "Gearbox drain plugs with a hexagon head (table 17-1-15): by pipe thread d (G1/2, G1, G1-1/4, G1-3/4), flange D, across corners D1, across flats S, hexagon height h, thread length L, b, undercut b1, chamfer C, undercut diameter d1 and mass; Q235A-F, sealed with a leather or paper ring (table 11-5-1). The handbook prints no standard number for the table.",
     "title": "Gearbox drain plugs", "title_zh": "减速器螺塞", "family": "lube_fitting", "table": "螺塞（表 17-1-15）",
     "columns": {"designation": "pipe thread d", "d": "pipe thread", "D": "flange diameter, mm", "D1": "hexagon across corners, mm", "S": "hexagon across flats, mm",
                 "h": "head height, mm", "L": "thread length, mm", "b": "mm", "b1": "undercut width, mm", "C": "chamfer, mm", "d1": "undercut diameter, mm", "mass_kg": "kg"},
     "extract": hex_drain_plugs},
    {**_LUBE, "id": "JB/ZQ 4444", "year": 2006, "iso": None, "vol": 5, "pages": [696, 697],
     "description_zh": "内六角螺塞（JB/ZQ 4444，PN 31.5 MPa，表 21-8-93）：按螺纹（M8×1~M64×2 米制，G1/8A~G3A 管螺纹）给出头部直径 d1、密封槽 d2、d3、宽 W、深 f1、螺纹长 l、总长 L、内六角 S 与深 t、对角 e 和千件质量。用作油箱、减速器的放油螺塞。",
     "description_en": "Hexagon socket plugs (JB/ZQ 4444, PN 31.5 MPa, table 21-8-93): by thread (metric M8x1..M64x2, pipe G1/8A..G3A), head diameter d1, port seal groove d2, d3, width W, depth f1, thread length l, overall length L, socket S and depth t, across corners e and mass per 1000. Used as drain plugs of tanks and gearboxes.",
     "title": "Hexagon socket plugs", "title_zh": "内六角螺塞", "family": "lube_fitting", "table": "内六角螺塞（表 21-8-93，摘自 JB/ZQ 4444—2006）",
     "columns": {"designation": "thread, e.g. M16x1.5 or G3/8A", "thread": "metric or pipe", "d": "metric major diameter, mm (null for pipe)", "pitch": "metric pitch, mm",
                 "d1": "head diameter, mm", "d2": "seal groove inner diameter, mm", "d3": "seal groove outer diameter, mm", "e_min": "socket across corners min, mm",
                 "l": "thread length, mm", "L": "overall length, mm", "S": "socket across flats, mm", "t_min": "socket depth min, mm", "W_min": "groove width min, mm",
                 "f1": "groove depth, mm", "x": "mm", "mass_per_1000_kg": "kg per 1000"},
     "extract": socket_plugs},
]


def spring_series(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for caption in ("12-2-9", "12-2-10", "12-2-11", "12-2-12"):
        for _, r in _ocr_rows(caption, None):
            r["table"] = caption
            rows.append(_flag(r, r["values"] == sorted(set(r["values"])) and min(r["values"]) > 0,
                              issues, "positive unique ascending series"))
    return rows, issues


def spring_calculation(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("12-2-19", None):
        r["designation"] = f"{r['d']:g}x{r['D']:g}"
        ok = (r["mandrel_max"] < r["D"] - r["d"] < r["D"] + r["d"] < r["sleeve_min"]
              and abs(r["limit_load"] / r["rate_per_turn"] - r["deflection_per_turn"]) < 0.03)
        rows.append(_flag(r, ok, issues, "mandrel/body/sleeve order and fj = Pj / single-turn rate"))
    return rows, issues


def disc_dimensions(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("12-6-2", "GB/T 1972"):
        r["designation"] = f"A{r['D']:g}"
        rows.append(_flag(r, r["D"] > r["d"] > 0 and abs(r["H0"] - r["t"] - r["h0"]) < 1e-8
                          and abs(r["f"] - 0.75 * r["h0"]) <= 0.006, issues, "diameters, H0=t+h0 and f=0.75h0 rounded"))
    return rows, issues


def spring_sections(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows(spec["table"], None):
        ok = (r["thicknesses"] == sorted(set(r["thicknesses"])) and min(r["thicknesses"]) > 0
              if "thicknesses" in r else r["upper_inclusive"] > r["lower_exclusive"] >= 0 and r["clearance"] > 0)
        rows.append(_flag(r, ok, issues, "positive section series or ordered clearance range"))
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 1972", "year": 2005, "vol": 3, "pages": [583],
     "title": "Disc springs, series A, categories 1 and 2", "title_zh": "A系列碟形弹簧（类别1和2）", "family": "disc_spring",
     "description_zh": "表12-6-2全部22行无支承面A系列，D8至112；不含类别3及B/C系列。P为约0.75h0处的参考载荷，不是疲劳认证。",
     "description_en": "All 22 series A category 1/2 rows without bearing flats, D8..112; excludes category 3 and B/C. P is reference load at approximately 0.75h0, not fatigue certification.",
     "table": "12-6-2", "columns": {"designation":"A + D", "D":"outside mm", "d":"inside mm", "t":"thickness mm", "h0":"cone height mm", "H0":"free height mm", "P":"reference N", "f":"reference deflection mm"}, "extract": disc_dimensions},
    {**_OCR, "id": "Disc spring guide clearance", "no_standard": True, "vol": 3, "pages": [590],
     "title": "Disc spring guide clearances", "title_zh": "碟簧导向间隙", "family": "disc_spring",
     "description_zh": "表12-6-8内外导向推荐间隙；原文未注明径向或直径，模型按直径差解释是工程假设。",
     "description_en": "Table 12-6-8 recommended guide clearance. Treating the unspecified clearance convention as a diametral difference is an explicit engineering assumption.",
     "table":"12-6-8", "columns":{"designation":"upper bound", "lower_exclusive":"mm", "upper_inclusive":"mm", "clearance":"mm"}, "extract":spring_sections},
    {**_OCR, "id":"Leaf spring sections", "no_standard":True, "vol":3, "pages":[617],
     "title":"Rectangular leaf spring sections", "title_zh":"矩形板弹簧截面系列", "family":"leaf_spring",
     "description_zh":"表12-11-1全部8种宽度的允许板厚；只规定截面，主片长、弧高、卷耳和副片长度需用户定义。",
     "description_en":"All eight widths and permitted thicknesses in table 12-11-1. Section data only; length, camber, eyes and graduated leaf lengths require user definition.",
     "table":"12-11-1", "columns":{"designation":"width", "width":"mm", "thicknesses":"permitted mm"}, "extract":spring_sections},
    {**_OCR, "id": "Helical spring series", "no_standard": True, "vol": 3, "pages": [523],
     "title": "Helical spring dimensional series", "title_zh": "圆柱螺旋弹簧尺寸系列", "family": "helical_spring",
     "description_zh": "压缩、拉伸及扭转弹簧的中径系列，以及压缩/拉伸有效圈数和压缩自由高度系列；不是完整产品规格。",
     "description_en": "Mean diameter series for helical springs, compression/extension active turns and compression free heights; not complete product designations.",
     "table": "12-2-9..12-2-12", "columns": {"designation": "series", "values": "published values", "secondary": "second-choice diameters", "table": "source table"},
     "extract": spring_series},
    {**_OCR, "id": "Helical spring calculation", "no_standard": True, "vol": 3, "pages": [528],
     "title": "Helical spring calculation parameters (curated subset)", "title_zh": "压缩、拉伸弹簧计算参数（选录）", "family": "helical_spring",
     "description_zh": "表12-2-19选录线径1.6和2 mm的完整区块。按线径和中径给出单圈刚度、导杆上限、套筒下限和初拉力。2x14的变形量与载荷/刚度不一致，保留未核实。不能宣称GB/T 2089产品或许用载荷认证。",
     "description_en": "Complete d=1.6 and 2 mm blocks of table 12-2-19: single-turn rate, mandrel/sleeve limits and initial tension. The 2x14 deflection disagrees with load/rate and remains unverified. Not GB/T 2089 product certification or a load rating for arbitrary materials.",
     "table": "12-2-19 (d=1.6, 2 mm subset)",
     "columns": {"designation": "d x D", "d": "wire mm", "D": "mean diameter mm", "allowable_stress": "reference MPa", "limit_load": "reference N", "deflection_per_turn": "mm", "rate_per_turn": "N/mm", "mandrel_max": "mm", "sleeve_min": "mm", "initial_tension": "reference N or null"},
     "extract": spring_calculation},
]


def trapezoidal_profile(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("6-1-7", "GB/T 5796.1—2005"):
        r["designation"] = f"{r['P']:g}"
        rows.append(_flag(r, 0 < r["ac"] < r["h3"] and abs(r["h3"] - 0.5 * r["P"] - r["ac"]) < 1e-9 and r["R1max"] == r["ac"] / 2 and r["R2max"] == r["ac"],
                          issues, "h3 = 0.5P + ac, R1max = ac/2, R2max = ac"))
    return rows, issues


def trapezoidal_dimensions(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    ac = {r["P"]: (r["ac"], r["h3"]) for _, r in _ocr_rows("6-1-7", "GB/T 5796.1—2005")}
    for _, r in _ocr_rows("6-1-8", "GB/T 5796.3—2005"):
        r["designation"] = f"Tr{r['d']:g}x{r['P']:g}"
        a, h3 = ac[r["P"]]
        ok = all(abs(x - y) < 1e-9 for x, y in ((r["d2"], r["d"] - 0.5 * r["P"]), (r["D4"], r["d"] + 2 * a), (r["d3"], r["d"] - 2 * h3), (r["D1"], r["d"] - r["P"])))
        rows.append(_flag(r, ok, issues, "d2 = d - 0.5P, D4 = d + 2ac, d3 = d - 2h3, D1 = d - P (table 6-1-7)"))
    return rows, issues


def trapezoidal_engagement(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("6-1-11", None):
        r["designation"] = f"{r['d_over']:g}-{r['d_upto']:g}/{r['P']:g}"
        rows.append(_flag(r, r["d_upto"] > r["d_over"] and 0 < r["N_over"] < r["N_upto"] == r["L_over"], issues, "N_over < N_upto = L_over"))
    return rows, issues


_TR = {**_OCR, "vol": 2, "family": "trapezoidal_screw"}
SPECS += [
    {**_TR, "id": "GB/T 5796.1", "year": 2005, "pages": [46], "title": "Trapezoidal screw threads - Basic profile", "title_zh": "梯形螺纹 牙型",
     "description_zh": "表6-1-7全部22种螺距（1.5~44 mm）的最大实体牙型：牙顶间隙ac、牙高H4=h3、圆角R1max和R2max。牙型角30°。",
     "description_en": "All 22 pitches (1.5..44 mm) of table 6-1-7, the maximum material profile: crest clearance ac, thread height H4 = h3 and root radii R1max, R2max. Flank angle 30 degrees.",
     "table": "6-1-7", "key": "designation",
     "columns": {"designation": "pitch P", "P": "pitch, mm", "ac": "crest clearance, mm", "h3": "external thread height = H4, mm", "R1max": "mm", "R2max": "mm"},
     "extract": trapezoidal_profile},
    {**_TR, "id": "GB/T 5796.3", "year": 2005, "pages": [46, 47], "title": "Trapezoidal screw threads - Basic dimensions", "title_zh": "梯形螺纹 基本尺寸",
     "description_zh": "表6-1-8全部155个直径/螺距组合（Tr8×1.5~Tr300×44）：中径d2=D2、内螺纹大径D4、外螺纹小径d3和内螺纹小径D1，以及第一/第二直径系列。d=36的3行D4和Tr140×6的d3与牙型公式不符，保留原印数值并标为unverified，不使用。",
     "description_en": "All 155 diameter/pitch combinations of table 6-1-8 (Tr8x1.5..Tr300x44): pitch diameter d2 = D2, internal major D4, external minor d3, internal minor D1 and the first/second diameter series. The three d=36 rows (D4) and Tr140x6 (d3) disagree with the profile formulas; they are kept as printed, marked unverified and not used.",
     "table": "6-1-8", "key": "designation",
     "columns": {"designation": "Tr d x P", "d": "nominal (major) diameter, mm", "series": "1 first choice, 2 second choice", "P": "pitch, mm", "d2": "pitch diameter = D2, mm",
                 "D4": "internal thread major diameter, mm", "d3": "external thread minor diameter, mm", "D1": "internal thread minor diameter, mm"},
     "extract": trapezoidal_dimensions},
    {**_TR, "id": "Trapezoidal thread engagement", "no_standard": True, "year": None, "pages": [50], "title": "Trapezoidal thread lengths of engagement", "title_zh": "梯形螺纹旋合长度",
     "description_zh": "表6-1-11全部45行：按公称直径范围和螺距给出N组旋合长度（N_over<l≤N_upto）和L组（l>L_over）。该节（1.6.2）摘自GB/T 5796.4—2005，表本身未注明标准号。90~180 P=18 的L组印为>800而N组≤300，标为unverified。",
     "description_en": "All 45 rows of table 6-1-11: by diameter range and pitch, normal (N: N_over < l <= N_upto) and long (L: l > L_over) lengths of engagement. The section (1.6.2) cites GB/T 5796.4-2005; the table itself prints no standard. The 90..180 P=18 row prints L > 800 while N <= 300 and is marked unverified.",
     "table": "6-1-11", "key": "designation",
     "columns": {"designation": "d_over-d_upto/P", "d_over": "diameter over, mm", "d_upto": "diameter up to and including, mm", "P": "pitch, mm",
                 "N_over": "group N lower bound (exclusive), mm", "N_upto": "group N upper bound, mm", "L_over": "group L lower bound (exclusive), mm"},
     "extract": trapezoidal_engagement},
]


def ball_screw_params(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    pref = {2.5, 5, 10, 20, 40}
    rows, issues = [], []
    for _, r in _ocr_rows("13-1-14", "GB/T 17587.2—1998"):
        ok = r["d0"] > 0 and r["Ph0"] > 0 and bool(r["preferred"]) == (r["Ph0"] in pref)
        rows.append(_flag(r, ok, issues, "positive d0/Ph0 and preferred iff lead in {2.5,5,10,20,40}"))
    return rows, issues


def ball_nut_mounting(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("13-1-15", "JB/T 9893—1999"):
        ok = (r["D1"] < r["D4"] < r["D"] and 0 < r["D5"] < r["D6"] and r["h"] > 0 and r["B"] > 0
              and r["designation"] == f"{r['d0']:g}{r['Ph0']:02.0f}")
        rows.append(_flag(r, ok, issues, "D1 < D4 < D, D5 < D6, positive B/h, code = d0 + 2-digit Ph0"))
    return rows, issues


def ball_screw_supports(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("13-1-30", "JB/T 3162—2011"):
        ok = 0 < r["d2"] < r["journal_d"] < r["d0"] and r["L1"] > 0 and r["m"] > 0
        rows.append(_flag(r, ok, issues, "d2 < journal_d < d0 and positive L1/m"))
    return rows, issues


_BS = {**_OCR, "vol": 3, "family": "ball_screw"}
SPECS += [
    {**_BS, "id": "GB/T 17587.2", "year": 1998, "pages": [745], "title": "Ball screws - Nominal diameters and leads", "title_zh": "滚珠丝杠副 公称直径和公称导程",
     "description_zh": "表13-1-14全部126个公称直径d0（6~200 mm）与公称导程Ph0（1~40 mm）的标准组合；带下划线的（导程2.5/5/10/20/40）为优先组合。超出该表的直径/导程组合视为非标准。",
     "description_en": "All 126 standard combinations of nominal diameter d0 (6..200 mm) and nominal lead Ph0 (1..40 mm) in table 13-1-14; underlined leads (2.5/5/10/20/40) are the preferred combinations. A diameter/lead pair outside this table is non-standard.",
     "table": "13-1-14", "key": "designation",
     "columns": {"designation": "d0 x Ph0", "d0": "nominal diameter, mm", "Ph0": "nominal lead, mm", "preferred": "true for a preferred (underlined) combination"},
     "extract": ball_screw_params},
    {**_BS, "id": "JB/T 9893", "year": 1999, "pages": [746], "title": "Ball screws - Internal-circulation nut mounting dimensions", "title_zh": "滚珠丝杠副 内循环滚珠螺母安装连接尺寸",
     "description_zh": "表13-1-15全部45个规格代号（1604~16020）内循环滚珠螺母的安装连接尺寸：定位止口D1、法兰外径D、螺栓分布圆D4、法兰厚B、螺栓孔D5、沉孔D6及深h（六孔）。只取非括号数值，不含括号内双螺母垫片预紧型。螺母全长未纳入标准，由用户给定。",
     "description_en": "All 45 spec codes (1604..16020) of the internal-circulation ball nut mounting dimensions in table 13-1-15: pilot boss D1, flange OD D, bolt circle D4, flange thickness B, bolt hole D5, counterbore D6 and depth h (six holes). Only unparenthesized values are kept; the bracketed double-nut shim-preload variant is excluded. The nut body length is not in the standard and is a user dimension.",
     "table": "13-1-15", "key": "designation",
     "columns": {"designation": "spec code, e.g. 1605", "d0": "nominal diameter, mm", "Ph0": "nominal lead, mm", "D1": "pilot boss diameter, mm", "D": "flange outside diameter, mm", "D4": "bolt circle diameter, mm", "B": "flange thickness, mm", "D5": "bolt hole diameter, mm", "D6": "counterbore diameter, mm", "h": "counterbore depth, mm"},
     "extract": ball_nut_mounting},
    {**_BS, "id": "JB/T 3162 support end", "cites": "JB/T 3162", "year": 2011, "pages": [761], "title": "Ball screws - Articulated support shaft ends", "title_zh": "滚珠丝杠副 铰接式支承轴端",
     "description_zh": "表13-1-30全部11行支承（铰接）轴端尺寸：按公称直径d0给出支承轴颈直径journal_d、挡圈槽径d2、轴颈长L1、挡圈槽宽m、槽外轴端最小余量n，以及推荐的深沟球轴承（手册荐用-2Z双防尘盖型，此处为GB/T 276等效代号）。d0=80、100各有两种轴颈/轴承可选。",
     "description_en": "All 11 rows of the support (articulated) shaft end dimensions in table 13-1-30: by nominal diameter d0, the support journal diameter journal_d, retaining-ring groove diameter d2, journal length L1, groove width m, minimum axial end margin n and the recommended deep groove ball bearing (the handbook recommends the shielded -2Z variant; the code here is the GB/T 276 boundary-dimension equivalent). d0 80 and 100 each list two journal/bearing options.",
     "table": "13-1-30", "key": "designation",
     "columns": {"designation": "recommended GB/T 276 bearing code", "d0": "nominal diameter, mm", "journal_d": "support journal diameter, mm", "d2": "retaining-ring groove diameter, mm", "L1": "journal length, mm", "m": "retaining-ring groove width, mm", "n_min": "minimum axial end margin, mm"},
     "extract": ball_screw_supports},
]


def ball_screw_fixed_ends(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    from collections import Counter

    raw = [r for _, r in _ocr_rows("13-1-26", "JB/T 3162—2011")]
    head = {d0: Counter(r["L"] - r["L1"] - r["L2"] for r in raw if r["d0"] == d0).most_common(1)[0][0] for d0 in {r["d0"] for r in raw}}
    rows, issues = [], []
    for r in raw:
        r["designation"] = f"{r['d0']:g}-{r['combination']}"
        ok = r["d1"] < r["d"] < r["d0"] and r["L"] - r["L1"] - r["L2"] == head[r["d0"]]
        rows.append(_flag(r, ok, issues, "d1 < d < d0 and drive end L - L1 - L2 equal to the other combinations of this d0"))
    return rows, issues


SPECS += [
    {**_BS, "id": "JB/T 3162 fixed end", "cites": "JB/T 3162", "year": 2011, "pages": [757, 758], "title": "Ball screws - Fixed shaft ends", "title_zh": "滚珠丝杠副 固定式轴端",
     "description_zh": "表13-1-26全部21行（d0 16~63，DF/TFT/QFC三种轴承组合）固定端轴端尺寸：轴承轴颈d、锁紧螺纹M、驱动轴颈d1、轴颈长L1、螺纹长L2、轴端全长L。d0=25 QFC行L-L1-L2与同径其他组合不符，标为unverified。键槽及轴端头部型式未收录。",
     "description_en": "All 21 rows of table 13-1-26 (d0 16..63, bearing combinations DF/TFT/QFC): bearing journal d, lock-nut thread M, drive journal d1, journal length L1, thread length L2 and overall end length L. The d0=25 QFC row disagrees with the other combinations on L - L1 - L2 and is unverified. Keyway and drive-head forms are not included.",
     "table": "13-1-26", "key": "designation",
     "columns": {"designation": "d0-combination, e.g. 16-DF", "d0": "nominal diameter, mm", "combination": "DF, TFT or QFC (table 13-1-27)", "d": "bearing journal, mm", "M": "lock-nut thread",
                 "d1": "drive journal, mm", "L1": "bearing journal length, mm", "L2": "thread length, mm", "L": "overall shaft end length, mm"},
     "extract": ball_screw_fixed_ends},
]


def linear_guide_mounting(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for _, r in _ocr_rows("8-3-11", "JB/T 7175.3—1996"):
        ok = r["B"] < r["C"] < r["B"] + 2 * r["W"] and r["d"] < r["B"] and min(r["H"], r["L"], r["F"]) > 0
        rows.append(_flag(r, ok, issues, "rail B < carriage hole span C < symmetric carriage width B+2W, d < B, positive H/L/F"))
    return rows, issues


SPECS += [{**_OCR, "id": "JB/T 7175.3", "year": 1996, "vol": 2, "pages": [1347],
    "title": "Four-raceway rolling linear guides - Mounting dimensions", "title_zh": "四滚道滚动直线导轨副安装连接尺寸",
    "description_zh": "表8-3-11全部7行（规格20~65）：装配高度H、滑块侧边距W、滑块横向及纵向孔距C/L、四孔螺纹M或光孔φ、导轨宽B、孔距F及孔径d。滑块全长、导轨高度和沉孔尺寸未给出，不借用相近产品尺寸。",
    "description_en": "All seven rows (sizes 20..65) of table 8-3-11: assembled height H, carriage side overhang W, transverse/longitudinal hole spans C/L, four threaded M or clearance phi holes, rail width B, pitch F and hole diameter d. Carriage overall length, rail height and counterbore dimensions are not supplied.",
    "family": "linear_guide", "table": "8-3-11", "key": "designation",
    "columns": {"designation": "size code as printed", "H": "assembled height, mm", "W": "carriage side to near rail side, mm", "C": "carriage transverse hole span, mm", "L": "carriage longitudinal hole span, mm", "M": "carriage mounting thread", "phi": "alternative carriage clearance hole, mm", "B": "rail width, mm", "F": "rail hole pitch, mm", "d": "rail hole diameter, mm"},
    "extract": linear_guide_mounting}]


def cylinder_series(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 2348 bores (table 21-1-3) and rods (21-1-4), keyed 'bore 63' / 'rod 36'; each series rises."""
    rows, issues = [], []
    for caption, kind in (("21-1-3", "bore"), ("21-1-4", "rod")):
        values = [(c["value"], c.get("preferred", True)) for _, c in _ocr_rows(caption, "GB/T 2348—1993")]
        for i, (v, preferred) in enumerate(values):
            r = {"designation": f"{kind} {v:g}", "kind": kind, "value": v, "preferred": preferred}
            rows.append(_flag(r, i == 0 or v > values[i - 1][0], issues, f"{kind} series rising"))
    return rows, issues


def stroke_series(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 2349 strokes by priority (tables 21-1-5, -6, -7); a stroke appears in one table only."""
    rows, issues, seen = [], [], set()
    for priority, caption in enumerate(("21-1-5", "21-1-6", "21-1-7"), 1):
        for _, c in _ocr_rows(caption, "GB/T 2349—1980"):
            r = {"designation": f"{c['value']:g}", "value": c["value"], "priority": priority}
            rows.append(_flag(r, c["value"] not in seen, issues, "stroke unique across the priority tables"))
            seen.add(c["value"])
    return rows, issues


def hydraulic_ports(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 2878.1 ports (table 21-6-24): d2 wide > d2 narrow > d4 > d5 > d1, d3 < minor diameter, L4 < L2."""
    rows, issues = [], []
    for _, c in _ocr_rows("21-6-24", "GB/T 2878.1—2011"):
        r = {"designation": c["thread"], **{k: c[k] for k in ("d2_wide", "d2_narrow", "d3", "d4", "d5", "L1", "L2", "L3", "L4", "Z")}}
        d1, pitch = _metric(c["thread"])
        r["d1"], r["P"] = d1, pitch
        ok = r["d2_wide"] > r["d2_narrow"] > r["d4"] > r["d5"] > d1 and (r["d3"] is None or r["d3"] < d1 - pitch) and (r["L2"] is None or r["L4"] < r["L2"])
        rows.append(_flag(r, ok, issues, "d2 wide > d2 narrow > d4 > d5 > d1, d3 < d1 - P and L4 < L2"))
    return rows, issues


def tie_rod_cylinders(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Tables 21-6-94 (SD basic) and 21-6-98 (CA/CB) by bore. The columns both print must agree;
    FP + PJ + PL = HL, W + HL = ZJ and ZJ + FL = XD; rods C < B < bore; tie rods inside the cap and
    their thread size never falling as the bore rises."""
    sd = {c["bore"]: c for _, c in _ocr_rows("21-6-94", None)}
    eye = {c["bore"]: c for _, c in _ocr_rows("21-6-98", None)}
    rows, issues = [], []
    dds = [_metric(s["DD"])[0] for s in sd.values()]
    for i, (bore, s) in enumerate(sd.items()):
        e = eye[bore]
        r = {"designation": f"{bore:g}", **{k: s[k] for k in ("bore", "MM_B", "KK_B", "A_B", "MM_C", "KK_C", "A_C", "BB", "DD", "E", "EE_01", "EE_02", "FP", "HL", "PJ", "PL", "TG", "W", "ZJ")},
             **{k: e[k] for k in ("CD", "EW", "FL", "L", "MR", "XD", "CB", "UB")}}
        dd = dds[i]
        same = all(s[k] == e[k] for k in ("MM_B", "KK_B", "A_B", "MM_C", "KK_C", "A_C", "E", "EE_01", "EE_02", "FP", "W"))
        ok = (same and s["FP"] + s["PJ"] + s["PL"] == s["HL"] and s["W"] + s["HL"] == s["ZJ"] and s["ZJ"] + e["FL"] == e["XD"]
              and (s["MM_C"] or 0) < s["MM_B"] < bore and s["TG"] + dd < s["E"] and e["FL"] > e["MR"] and dd <= min(dds[i + 1:], default=dd))
        rows.append(_flag(r, ok, issues, "tables 21-6-94/98 agree, FP+PJ+PL=HL, W+HL=ZJ, ZJ+FL=XD, rods C<B<bore, TG+DD<E, FL>MR, tie-rod size not above every larger bore's"))
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 2348", "year": 1993, "vol": 5, "pages": [30], "iso": "ISO 3320", "table": "21-1-3, 21-1-4",
     "title": "Fluid power - Cylinder bores and piston rod diameters", "title_zh": "液压气动系统及元件 缸内径及活塞杆外径",
     "description_zh": "表21-1-3缸内径8~500（括号内为非优先值）与表21-1-4活塞杆外径4~360，按「bore 63」「rod 36」查。",
     "description_en": "Cylinder bores 8..500 (table 21-1-3, bracketed values non-preferred) and piston rod diameters 4..360 (table 21-1-4), keyed 'bore 63' or 'rod 36'.",
     "family": "hydraulic_cylinder", "key": "designation",
     "columns": {"designation": "'bore D' or 'rod d'", "kind": "bore or rod", "value": "diameter, mm", "preferred": "false for bracketed bores"},
     "extract": cylinder_series},
    {**_OCR, "id": "GB/T 2349", "year": 1980, "vol": 5, "pages": [30], "iso": None, "table": "21-1-5, 21-1-6, 21-1-7",
     "title": "Fluid power - Cylinder piston strokes", "title_zh": "液压气动系统及元件 缸活塞行程",
     "description_zh": "表21-1-5~21-1-7活塞行程系列25~4000，priority 为选用优先次序 1~3；超过 4000 按 R10/R40。",
     "description_en": "Piston strokes 25..4000 from tables 21-1-5..21-1-7 with priority 1..3 in that order; above 4000 the R10/R40 series applies.",
     "family": "hydraulic_cylinder", "key": "designation",
     "columns": {"designation": "stroke as text", "value": "stroke, mm", "priority": "1 (table 21-1-5), 2 (21-1-6) or 3 (21-1-7)"},
     "extract": stroke_series},
    {**_OCR, "id": "GB/T 2878.1", "year": 2011, "vol": 5, "pages": [331], "iso": "ISO 6149-1", "table": "21-6-24",
     "title": "Hydraulic fluid power - Ports with ISO 261 metric threads and O-ring sealing", "title_zh": "液压传动连接 带米制螺纹和O形圈密封的油口",
     "description_zh": "表21-6-24全部14种油口螺纹 M8×1~M60×2：凸台平面直径 d2（宽/窄）、钻孔参考径 d3、d4、O形圈锥口 d5、L1~L4 与锥角 Z。",
     "description_en": "All 14 port threads M8x1..M60x2 of table 21-6-24: spot-face diameter d2 (wide/narrow), reference drill d3, d4, O-ring chamfer d5, depths L1..L4 and angle Z.",
     "family": "hydraulic_port", "key": "designation",
     "columns": {"designation": "thread d1 x P", "d1": "thread diameter, mm", "P": "pitch, mm", "d2_wide": "spot face with identification ridge, min, mm", "d2_narrow": "spot face without ridge, min, mm",
                 "d3": "drill, reference, mm (none for M20x1.5)", "d4": "mm", "d5": "O-ring chamfer diameter +0.1, mm", "L1": "chamfer depth +0.4, mm", "L2": "full thread depth, min, mm",
                 "L3": "spot face depth, max, mm", "L4": "mm, min", "Z": "chamfer angle, degrees"},
     "extract": hydraulic_ports},
    {**_OCR, "id": "Tie-rod hydraulic cylinder", "no_standard": True, "year": None, "iso": None, "vol": 5, "pages": [392, 395], "table": "21-6-94, 21-6-98",
     "title": "Light tie-rod hydraulic cylinders, basic SD and CA/CB cap mountings", "title_zh": "轻型拉杆式液压缸 SD 基本型及 CA/CB 耳环安装外形尺寸",
     "description_zh": "手册第21篇7.5节武汉产 WYX01 系列（额定 7/14MPa）缸径 32~250 共 14 行：B/C 型杆径 MM、杆端螺纹 KK 与长 A、拉杆螺纹 DD 及伸出 BB、端盖方 E、拉杆孔距 TG、油口 EE、FP/PJ/PL/HL/W/ZJ 轴向尺寸，以及单耳环 CD/EW/FL/MR/XD 与双耳环 CB/UB。缸筒壁厚、端盖厚度和活塞宽度未给出。",
     "description_en": "The 14 bores 32..250 of the WYX01 light tie-rod series (7/14 MPa) in handbook section 21-7.5: B/C rod MM, rod thread KK and length A, tie-rod thread DD and projection BB, square cap E, tie-rod pitch TG, ports EE, axial FP/PJ/PL/HL/W/ZJ, single eye CD/EW/FL/MR/XD and clevis CB/UB. Tube wall, cap thicknesses and piston width are not given.",
     "family": "hydraulic_cylinder", "key": "designation",
     "columns": {"designation": "bore as text", "bore": "mm", "MM_B": "B (heavy) rod, mm", "KK_B": "B rod thread", "A_B": "B rod thread length, mm", "MM_C": "C (standard) rod, mm", "KK_C": "C rod thread", "A_C": "C rod thread length, mm",
                 "BB": "tie-rod projection at the cap end, mm", "DD": "tie-rod thread", "E": "square cap side, mm", "EE_01": "pipe-thread port", "EE_02": "metric port", "FP": "head face to head port centre, mm",
                 "HL": "cap faces apart, mm + stroke", "PJ": "port centres apart, mm + stroke", "PL": "cap-end port centre to rear face, mm", "TG": "tie-rod square pitch, mm", "W": "head face to rod shoulder, mm",
                 "ZJ": "rod shoulder to rear face, mm + stroke", "CD": "eye pin bore H9, mm", "EW": "eye width, mm", "FL": "rear face to pin centre, mm", "L": "eye swing clearance, mm", "MR": "eye end radius, mm",
                 "XD": "rod shoulder to pin centre, mm + stroke", "CB": "clevis gap, mm", "UB": "clevis width, mm"},
     "extract": tie_rod_cylinders},
]


def valve_mounting_surfaces(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Stack valve mounting surfaces (handbook section 21-7 4.3, figures b, g, c). Every port lies
    inside the bolt rectangle, ports clear each other by 1 mm, and the bolt spans and A/B row agree
    with the independently printed DCG mounting faces on page 486."""
    feats = [c for _, c in _ocr_rows("21-7-149 figure", "GB/T 8099; ISO 4401")]
    faces = {c["size"]: c for _, c in _ocr_rows("21-7-35/36 mounting faces", "ISO 4401")}
    rows, issues = [], []
    for c in feats:
        same = [o for o in feats if o["size"] == c["size"]]
        bolts = [o for o in same if o["kind"] == "bolt"]
        ok = True
        if c["kind"] == "port":
            xs, ys = [b["x"] for b in bolts], [b["y"] for b in bolts]
            ok = min(xs) < c["x"] < max(xs) and min(ys) < c["y"] < max(ys)
            ok &= all(math.dist((c["x"], c["y"]), (o["x"], o["y"])) >= (c["d"] + o["d"]) / 2 + 1 for o in same if o["kind"] == "port" and o is not c)
        face = faces.get(c["size"].split("-")[0])
        f1 = next(b for b in bolts if b["feature"] == "F1")
        f2 = next(b for b in bolts if b["feature"] == "F2")
        f3 = next(b for b in bolts if b["feature"] == "F3")
        f4 = next(b for b in bolts if b["feature"] == "F4")
        ok &= face is not None and f2["x"] - f1["x"] == face["bolt_x"] and f4["y"] - f1["y"] == face["bolt_y_left"] and f3["y"] - f2["y"] == face["bolt_y_right"]
        if face and c["feature"] in ("A", "B") and face["port_row_y"] is not None:
            ok &= c["y"] == face["port_row_y"]
        if face and c["kind"] == "port" and face["port_d"] is not None:
            ok &= c["d"] == face["port_d"]
        r = {"designation": f"{c['size']} {c['feature']}", **c}
        rows.append(_flag(r, ok, issues, "port inside the bolt rectangle and 1 mm clear of other ports; bolt spans and A/B row as printed on p486"))
    return rows, issues


SPECS += [{**_OCR, "id": "ISO 4401", "cites": "GB/T 8099 and ISO 4401", "year": None, "iso": None, "vol": 5, "pages": [572, 486], "table": "21-7-149 (section 4.3 figures b, g, c)",
    "title": "Hydraulic fluid power - Four-port directional valve mounting surfaces", "title_zh": "液压叠加阀安装面（四油口方向阀安装面）",
    "description_zh": "手册第21篇4.3节液压叠加阀安装面图（按 GB/T 8099 与 ISO 4401）：规格03（φ6通径，图b）、05（φ10 I型，图g）和05-II（φ10 II型带 T_B，图c）的油口 P/T/A/B 及螺钉孔 F1~F4 坐标、油口直径和螺纹。原点为左上螺钉 F1，y 向下。螺纹孔深未注出；φ5、φ16、φ20、φ32 图未录入。",
    "description_en": "Stack valve mounting surface drawings of handbook section 21-4.3 (to GB/T 8099 and ISO 4401): port P/T/A/B and bolt F1..F4 coordinates, port diameters and bolt threads for size 03 (phi6 bore, figure b), 05 (phi10 type I, figure g) and 05-II (phi10 type II with T_B, figure c). Origin at bolt F1, y printed downward. Bolt thread depths are not printed; the phi5, phi16, phi20 and phi32 figures are not transcribed.",
    "family": "valve_manifold", "key": "designation",
    "columns": {"designation": "'size feature', such as '03 P'", "size": "03, 05 or 05-II", "nominal_bore": "nominal bore of the figure, mm", "feature": "port P/T/A/B/TB or bolt F1..F4",
                "kind": "port or bolt", "x": "from F1, mm", "y": "from F1, printed downward, mm", "d": "port diameter, mm, or bolt thread"},
    "extract": valve_mounting_surfaces}]


def tank_capacities(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """JB/T 7938 tank nominal capacities (table 21-1-9), rising."""
    rows, issues, last = [], [], 0.0
    for _, c in _ocr_rows("21-1-9", "JB/T 7938—2010"):
        rows.append(_flag({"designation": f"{c['value']:g}", "value": c["value"]}, c["value"] > last, issues, "capacity series rising"))
        last = c["value"]
    return rows, issues


def air_breathers(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """EF breathers (table 21-8-189): basket a < screw circle b < flange c, the screw fits between
    basket and flange edge, the designation's bore is under the basket, and every size grows."""
    rows, issues, prev = [], [], None
    for _, c in _ocr_rows("21-8-189", None):
        r = {**c}
        d = float(re.match(r"M(\d+)", c["screw"]).group(1))
        bore = float(c["designation"].split("-")[1])
        ok = c["a"] < c["b"] < c["c"] and (c["b"] - c["a"]) / 2 > d / 2 and (c["c"] - c["b"]) / 2 > d / 2 and bore < c["a"]
        ok &= prev is None or all(c[k] > prev[k] for k in ("A", "B", "a", "b", "c", "fill_flow", "air_flow"))
        rows.append(_flag(r, ok, issues, "a < b < c with room for the screw, bore < a, sizes rising"))
        prev = c
    return rows, issues


def suction_filters(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """TF threaded suction filters (table 21-8-157): bolt square B < flange A, the flange bolts clear
    the body D on the diagonal, L3 < L1, H < L2 and the outlet thread under the body."""
    rows, issues = [], []
    for _, c in _ocr_rows("21-8-157", None):
        r = {**c}
        d1 = _metric(c["M"])[0]
        ok = c["B"] < c["A"] and c["B"] / math.sqrt(2) > c["D"] / 2 + c["d"] / 2 and c["L3"] < c["L1"] and c["H"] < c["L2"] and d1 < c["D"]
        rows.append(_flag(r, ok, issues, "B < A, diagonal bolts clear D, L3 < L1, H < L2, M < D"))
    return rows, issues


_TANK = {**_OCR, "vol": 5, "key": "designation", "family": "hydraulic_tank"}
SPECS += [
    {**_TANK, "id": "JB/T 7938", "year": 2010, "iso": None, "pages": [31], "table": "21-1-9",
     "title": "Hydraulic power units - Nominal tank capacities", "title_zh": "液压泵站油箱公称容量系列",
     "description_zh": "表21-1-9液压泵站油箱公称容量 2.5~6300 L；超过 6300 L 按 GB/T 321 R10。",
     "description_en": "Nominal hydraulic power unit tank capacities 2.5..6300 L of table 21-1-9; above 6300 L the R10 series applies.",
     "columns": {"designation": "capacity as text", "value": "nominal capacity, L"}, "extract": tank_capacities},
    {**_TANK, "id": "EF air breather", "no_standard": True, "year": None, "iso": None, "pages": [776], "table": "21-8-189",
     "title": "EF series hydraulic air breathers", "title_zh": "EF 系列液压空气滤清器",
     "description_zh": "表21-8-189 EF1-25~EF8-120 共 8 种：加油与空气流量、滤网深 A、盖高 B、滤网径 a、螺钉分布圆 b、法兰径 c 与 4 只螺钉。a/b/c 的含义按图示解读。厂商产品系列。",
     "description_en": "The eight EF breathers EF1-25..EF8-120 of table 21-8-189: fill and air flows, basket depth A, cap height B, basket diameter a, screw circle b, flange diameter c and four screws (a/b/c read from the figure). Vendor series.",
     "columns": {"designation": "type", "fill_flow": "L/min", "air_flow": "L/min", "oil_filter_area": "cm2", "A": "basket depth below the flange, mm", "B": "cap height above the flange, mm",
                 "a": "basket diameter, mm", "b": "screw circle, mm", "c": "flange diameter, mm", "screw": "4 screws", "air_rating": "air filter rating, mm"},
     "extract": air_breathers},
    {**_TANK, "id": "TF suction filter", "no_standard": True, "year": None, "iso": None, "pages": [753], "table": "21-8-157",
     "title": "TF (LXZ) suction filters, threaded outlet", "title_zh": "螺纹连接的 TF（LXZ）型吸油过滤器",
     "description_zh": "表21-8-157 TF-25~TF-160 共 5 种：法兰下长 L1、法兰上高 L2、进油段 L3、出口高 H、出口螺纹 M、筒径 D、方法兰 A、螺孔方距 B、C1~C3 与 4×d。厂商产品系列。",
     "description_en": "The five TF-25..TF-160 filters of table 21-8-157: length below the flange L1, head above it L2, inlet zone L3, outlet height H, outlet thread M, body D, square flange A, bolt square B, C1..C3 and 4 x d. Vendor series.",
     "columns": {"designation": "type", "L1": "flange to bottom, mm", "L2": "flange to head top, mm", "L3": "inlet zone, mm", "H": "outlet height above the flange, mm", "M": "outlet thread",
                 "D": "body diameter, mm", "A": "square flange, mm", "B": "bolt square, mm", "C1": "mm", "C2": "mm", "C3": "mm", "d": "flange holes, mm"},
     "extract": suction_filters},
]


def _rows_by_bore(caption: str) -> dict[float, dict]:
    return {c["bore"]: c for _, c in _ocr_rows(caption, "ISO 15552")}


def iso15552_cylinders(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Table 23-4-96, single rod with its MF flange. Every column the double-rod continuation also
    prints must agree with it; where they differ, the single-rod value is kept only if every
    independent table printing that quantity agrees with it (TG: the flange table and table 23-4-97;
    SW: C1 of table 23-4-97; B: flange centre hole D and table 23-4-97). Also ZM = 2 WH + l8,
    W = WH - MF, ZF = WH + l8 + MF, flange TG and E equal the cylinder's, D = B, TG < E and R, TF
    inside E, UF."""
    flange, prof = _rows_by_bore("23-4-96 MF"), _rows_by_bore("23-4-97")
    single, double = {}, {}
    for _, t in _ocr_tables(["23-4-96"]):
        target = single if "PL" in t["columns"] else double
        target.update({r[0]: dict(zip(t["columns"], r)) for r in t["rows"]})
    independent = {"TG": lambda b: [flange[b]["TG"]] + ([prof[b]["TG"]] if b in prof else []),
                   "SW": lambda b: [prof[b]["C1"]] if b in prof else [],
                   "B": lambda b: [flange[b]["D"]] + ([prof[b]["B"]] if b in prof else [])}
    rows, issues = [], []
    for bore, s in single.items():
        d, f = double[bore], flange[bore]
        r = {"designation": f"{bore:g}", **s, **{k: f[k] for k in ("D", "FB", "R", "MF", "TF", "UF", "L4", "W", "ZF")}, "flange_bolt": f["bolt"], "ZM": d["ZM"]}
        notes = []
        for k in ("A", "B", "BG", "E", "KK", "l2", "l3", "l8", "RT", "SW", "TG", "VD", "WH"):
            if s[k] != d[k]:
                others = independent.get(k, lambda b: [])(bore)
                if others and all(o == s[k] for o in others):
                    notes.append(f"double-rod rows print {k} {d[k]:g}; single-rod {s[k]:g} agrees with {len(others)} independent table(s)")
                else:
                    notes.append(f"{k}: single-rod {s[k]:g}, double-rod {d[k]:g}, independent {others}")
                    r["status"] = "unverified"
        if notes:
            r["note"] = "; ".join(notes)
        ok = (d["ZM"] == 2 * s["WH"] + s["l8"] and f["W"] == s["WH"] - f["MF"] and f["ZF"] == s["WH"] + s["l8"] + f["MF"]
              and f["TG"] == s["TG"] and f["E"] == s["E"] and f["D"] == s["B"] and s["TG"] < s["E"] and f["R"] < f["E"] and f["TF"] < f["UF"])
        _flag(r, ok and r.get("status") != "unverified", issues, "single/double rows agree or are resolved by an independent table, ZM = 2WH + l8, W = WH - MF, ZF = WH + l8 + MF, flange TG/E/D match")
        rows.append(r)
    return rows, issues


def iso15552_profile_cylinders(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Table 23-4-97 single rod with the table 23-4-98 flange. The double-rod rows must agree except
    ZM; where MM differs, the single-rod value is kept only if it is larger than both the rod thread
    KK and the wrench flat C1 of the same row while the double-rod value is not. The ISO columns must
    equal table 23-4-96 (AM = A, B, KK, TG, RT, VA, WH, L2 = l8, C1 = SW), the minima and maxima
    must hold (BG, PL, VD at least, E at most), ZJ = WH + L2, and the flange FB, MF, R, TF, W, ZF
    must equal table 23-4-96 with E and UF within its maxima."""
    iso = {}
    for _, t in _ocr_tables(["23-4-96"]):
        if "PL" in t["columns"]:
            iso.update({r[0]: dict(zip(t["columns"], r)) for r in t["rows"]})
    iso_f = _rows_by_bore("23-4-96 MF")
    double, f98 = _rows_by_bore("23-4-97 double"), _rows_by_bore("23-4-98 MF")
    rows, issues = [], []
    for bore, s in _rows_by_bore("23-4-97").items():
        d, f, i, fi = double[bore], f98[bore], iso[bore], iso_f[bore]
        r = {"designation": f"{bore:g}", **s, "ZM": d["ZM"], "flange_E": f["E"], "flange_UF": f["UF"]}
        kk = _metric(s["KK"])[0]
        ok = all(s[k] == d[k] for k in s if k != "MM")
        if s["MM"] != d["MM"]:
            ok &= s["MM"] > max(kk, s["C1"]) >= d["MM"]
            r["note"] = (f"double-rod rows print MM {d['MM']:g}, which is not larger than the rod thread {s['KK']} and the wrench flat C1 {s['C1']:g} "
                         f"of the same row; the single-rod MM {s['MM']:g} is used")
        ok &= (s["AM"] == i["A"] and all(s[k] == i[k] for k in ("B", "KK", "TG", "RT", "VA", "WH")) and s["L2"] == i["l8"] and s["C1"] == i["SW"]
               and s["BG"] >= i["BG"] and s["PL"] >= i["PL"] and s["VD"] >= i["VD"] and s["E"] <= i["E"] and s["ZJ"] == s["WH"] + s["L2"]
               and all(f[k] == fi[k] for k in ("FB", "MF", "R", "TF", "W", "ZF")) and f["E"] <= fi["E"] and f["UF"] <= fi["UF"] and s["MM"] < bore)
        rows.append(_flag(r, ok, issues, "single/double rows agree, ISO columns equal table 23-4-96, minima/maxima, ZJ = WH + L2, flange matches table 23-4-96"))
    return rows, issues


def pipe_threads(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 7307 (table 6-1-28): P = 25.4 / n, h = 0.640327 P, d2 = d - 0.640327 P and
    d1 = d - 1.280654 P to the printed rounding, and d rising."""
    rows, issues, last = [], [], 0.0
    for _, c in _ocr_rows("6-1-28", "GB/T 7307—2001"):
        p = 25.4 / c["n"]
        r = {"designation": f"G{c['size']}", **{k: c[k] for k in ("size", "n", "P", "h", "r", "d", "d2", "d1")}}
        ok = (abs(c["P"] - p) < 6e-4 and abs(c["h"] - 0.640327 * p) < 6e-4 and abs(c["d2"] - (c["d"] - 0.640327 * p)) < 1.5e-3
              and abs(c["d1"] - (c["d"] - 1.280654 * p)) < 1.5e-3 and c["d"] > last)
        rows.append(_flag(r, ok, issues, "P = 25.4/n, h, d2 and d1 from d and P, d rising"))
        last = c["d"]
    return rows, issues


def vacuum_cups(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Standard round vacuum cups (p1648): effective diameter below the cup diameter, and effective
    diameter, force, volume, workpiece radius and mass all rising with the cup."""
    rows, issues, prev = [], [], None
    for _, c in _ocr_rows("标准圆形吸盘的主要技术参数", None):
        r = {"designation": f"{c['diameter']:g}", **{k: v for k, v in c.items() if k != "height_comp"}}
        ok = c["effective_diameter"] < c["diameter"] and _metric(c["thread"]) is not None
        ok &= prev is None or all(c[k] > prev[k] for k in ("diameter", "effective_diameter", "force_07", "volume", "min_radius", "mass"))
        rows.append(_flag(r, ok, issues, "effective diameter < cup diameter, every column rising"))
        prev = c
    return rows, issues


_PNEU = {**_OCR, "vol": 5, "key": "designation", "family": "pneumatic_cylinder"}
SPECS += [
    {**_PNEU, "id": "ISO 15552", "year": None, "iso": None, "pages": [1496, 1497], "table": "23-4-96",
     "title": "Pneumatic fluid power - Cylinders with detachable mountings, bores 32 to 320 mm - Basic, mounting and accessories dimensions",
     "title_zh": "ISO 15552 标准普通型气缸基本尺寸及前后法兰安装尺寸",
     "description_zh": "表23-4-96 缸径 32~320 共 11 行单出杆基本尺寸 A、B、BG、E、KK、l2、l3、l8、PL、RT、SW、TG、VA、VD、WH，双出杆 ZM，以及 MF1/MF2 前后法兰 D、FB、R、MF、TF、UF、L4、螺钉、W、ZF。表中无活塞杆径和油口。",
     "description_en": "The 11 bores 32..320 of table 23-4-96: single-rod A, B, BG, E, KK, l2, l3, l8, PL, RT, SW, TG, VA, VD, WH, double-rod ZM, and the MF1/MF2 flange D, FB, R, MF, TF, UF, L4, screws, W and ZF. The table gives no rod diameter and no ports.",
     "columns": {"designation": "bore as text", "bore": "mm", "A": "rod thread length, mm", "B": "front spigot d11 (rear BA), mm", "BG": "mounting thread depth, min, mm", "E": "square cap, max, mm",
                 "KK": "rod thread", "l2": "mm", "l3": "max, mm", "l8": "cap faces apart, mm + stroke", "PL": "port centre from the cap face, min, mm", "RT": "4 mounting threads per cap face",
                 "SW": "rod wrench flat, mm", "TG": "mounting thread square pitch, mm", "VA": "rear spigot length, mm", "VD": "front spigot length, min, mm", "WH": "front face to rod shoulder, mm",
                 "D": "flange centre hole H11, mm", "FB": "flange frame holes H13, mm", "R": "frame-hole pitch across E, mm", "MF": "flange thickness, mm", "TF": "frame-hole pitch along UF, mm",
                 "UF": "flange length, max, mm", "L4": "screw counterbore depth, mm", "W": "front flange face to rod shoulder, mm", "ZF": "rod shoulder to rear flange face, mm + stroke",
                 "flange_bolt": "cylinder screws", "ZM": "double rod: rod shoulders apart, mm + 2 strokes", "note": "how a single/double-rod disagreement was resolved"},
     "extract": iso15552_cylinders},
    {**_PNEU, "id": "ISO 15552 profile cylinder", "no_standard": True, "year": None, "iso": "ISO 15552", "pages": [1498, 1499], "table": "23-4-97, 23-4-98",
     "title": "ISO 15552 profile cylinders, bores 32 to 125 mm, and their flange", "title_zh": "ISO 15552 标准型材气缸（φ32~125）及法兰连接件尺寸",
     "description_zh": "表23-4-97 缸径 32~125 共 7 行型材气缸：活塞杆 MM、油口 EE（G 螺纹）、AM、B、BG、E、J2、J3、KK、L1、L2、L7、PL、RT、TG、VA、VD、WH、ZJ、扳手 C1~C3、双出杆 ZM，及表23-4-98 法兰实际宽 E 与长 UF。",
     "description_en": "The seven bores 32..125 of table 23-4-97 profile cylinders: rod MM, G-thread ports EE, AM, B, BG, E, J2, J3, KK, L1, L2, L7, PL, RT, TG, VA, VD, WH, ZJ, wrench sizes C1..C3, double-rod ZM, and the actual flange width E and length UF of table 23-4-98.",
     "columns": {"designation": "bore as text", "bore": "mm", "AM": "rod thread length, mm", "B": "front spigot d11, mm", "BG": "mounting thread depth, mm", "E": "square body, mm", "EE": "port thread (GB/T 7307 G)",
                 "J2": "mm", "J3": "mm", "KK": "rod thread", "L1": "mm", "L2": "cap faces apart, mm + stroke", "L7": "mm", "MM": "rod diameter f8, mm", "PL": "port centre from the cap face, mm",
                 "RT": "mounting thread", "TG": "mounting thread square pitch, mm", "VA": "rear spigot length, mm", "VD": "front spigot length, mm", "WH": "front face to rod shoulder, mm",
                 "ZJ": "rear face to rod shoulder, mm + stroke", "C1": "rod wrench flat, mm", "C2": "rod-end nut, mm", "C3": "hexagon socket, mm", "ZM": "double rod, mm + 2 strokes",
                 "flange_E": "flange width (table 23-4-98), mm", "flange_UF": "flange length (table 23-4-98), mm", "note": "how a single/double-rod disagreement was resolved"},
     "extract": iso15552_profile_cylinders},
    {**_OCR, "id": "GB/T 7307", "year": 2001, "vol": 2, "pages": [59], "iso": "ISO 228-1", "table": "6-1-28", "family": "pneumatic_cylinder",
     "title": "55 degree non-sealing pipe threads", "title_zh": "55°非密封管螺纹",
     "description_zh": "表6-1-28 尺寸代号 1/16~6 共 24 种 G 螺纹：每 25.4mm 牙数 n、螺距 P、牙高 h、圆弧半径 r、大径 d、中径 d2、小径 d1，按「G1/4」查。",
     "description_en": "The 24 G threads 1/16..6 of table 6-1-28: threads per 25.4 mm n, pitch P, depth h, root radius r, major d, pitch d2 and minor d1 diameters, keyed 'G1/4'.",
     "columns": {"designation": "G + size code", "size": "size code", "n": "threads per 25.4 mm", "P": "pitch, mm", "h": "thread depth, mm", "r": "root radius, mm",
                 "d": "major diameter d = D, mm", "d2": "pitch diameter, mm", "d1": "minor diameter, mm"},
     "extract": pipe_threads},
    {**_OCR, "id": "Vacuum cup", "no_standard": True, "year": None, "iso": None, "vol": 5, "pages": [1648], "table": "标准圆形吸盘的主要技术参数", "family": "vacuum_gripper",
     "title": "Standard round vacuum cups", "title_zh": "标准圆形真空吸盘主要技术参数",
     "description_zh": "第23篇7章3.3节例1所附表：标准圆形吸盘直径 20~50 共 4 种的接口螺纹、有效吸盘直径、-0.7bar 下脱离力、吸盘容积、工件最小半径与质量。未给出吸盘高度等外形尺寸。厂商产品数据。",
     "description_en": "The table after example 1 of section 23-7 3.3: four standard round cups Ø20..50 with connection thread, effective diameter, breakaway force at -0.7 bar, cup volume, smallest workpiece radius and mass. No cup height or outline is given. Vendor data.",
     "columns": {"designation": "cup diameter as text", "diameter": "mm", "thread": "connection thread", "effective_diameter": "mm", "force_07": "breakaway force at -0.7 bar, N",
                 "volume": "cup volume, cm3", "min_radius": "smallest workpiece radius R, mm", "mass": "g"},
     "extract": vacuum_cups},
]


def raised_faces(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """Table 10-2-40: raised face d rising with DN in every PN column, f1 never falling."""
    rows, issues, prev = [], [], None
    for _, c in _ocr_rows("10-2-40", None):
        r = {"designation": f"DN{c['DN']}", **c}
        ok = prev is None or (all(c[k] > prev[k] for k in c if k.startswith("d_")) and c["f1"] >= prev["f1"])
        rows.append(_flag(r, ok, issues, "d rising with DN in every PN column, f1 not falling"))
        prev = c
    return rows, issues


def slip_on_flanges(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 9116 SO flanges (tables 10-2-64/65). The connection dimensions D, K, L, n and bolt must
    equal the independent GB/T 9113 integral flange table of the same PN (10-2-43/44); the bore B
    clears the pipe A in both series, the hub N clears B and stays inside the bolt holes (K - L > N),
    the raised face d of table 10-2-40 lies between B and K - L, the clearance hole L exceeds the bolt
    and the flange thickness C is below the height H."""
    rf = {c["DN"]: c for _, c in _ocr_rows("10-2-40", None)}
    rows, issues = [], []
    for caption, integral_cap, pn in (("10-2-64", "10-2-43", 10), ("10-2-65", "10-2-44", 16)):
        integral = {c["DN"]: c for _, c in _ocr_rows(integral_cap, "GB/T 9113—2010")}
        for _, c in _ocr_rows(caption, "GB/T 9116—2010"):
            i, d = integral[c["DN"]], rf[c["DN"]][f"d_PN{pn}"]
            bolt = float(re.match(r"M(\d+)", c["bolt"]).group(1))
            r = {"designation": f"DN{c['DN']} PN{pn}", "PN": pn, **c, "d": d, "f1": rf[c["DN"]]["f1"]}
            ok = (all(c[k] == i[k] for k in ("D", "K", "L", "n", "bolt")) and c["B_I"] > c["A_I"] and c["B_II"] > c["A_II"]
                  and c["N_I"] > c["B_I"] and c["N_II"] > c["B_II"] and c["K"] - c["L"] > max(c["N_I"], c["N_II"])
                  and max(c["B_I"], c["B_II"]) < d < c["K"] - c["L"] and c["L"] > bolt and c["C"] < c["H"] and c["K"] < c["D"])
            rows.append(_flag(r, ok, issues, "connection equals table 10-2-43/44, B > A, N > B, K - L > N, B < d < K - L, L > bolt, C < H"))
    return rows, issues


def compression_fittings(_pdf_dir: Path, spec: dict) -> tuple[list[dict], list[str]]:
    """GB/T 3737 straight couplings and GB/T 3740 elbows (tables 21-8-28/29). Thread, bore d1 and
    nut S must agree between the two independent tables for each series and tube; d1 < D0 < thread
    < S; the nut span exceeds the body (L6c > L6, L7c > L7) and the references a3 < L6, a4 < L7, l5 < L7."""
    straight = {(c["series"], c["D0"]): c for _, c in _ocr_rows("21-8-28", "GB/T 3737—2008")}
    elbow = {(c["series"], c["D0"]): c for _, c in _ocr_rows("21-8-29", "GB/T 3740—2008")}
    rows, issues = [], []
    for key, s in straight.items():
        e = elbow[key]
        thread = _metric(s["D"])[0]
        r = {"designation": f"{s['series']}{s['D0']:g}", **s, **{k: e[k] for k in ("L7", "L7c", "l5", "a4", "S2_forged", "S2_machined")}}
        ok = (all(s[k] == e[k] for k in ("pmax", "D", "d1", "S")) and s["d1"] < s["D0"] < thread < s["S"]
              and s["L6c"] > s["L6"] and e["L7c"] > e["L7"] and s["a3"] < s["L6"] and e["a4"] < e["L7"] and e["l5"] < e["L7"])
        rows.append(_flag(r, ok, issues, "tables 21-8-28/29 agree on pmax, thread, d1 and S; d1 < D0 < thread < S; L6c > L6, L7c > L7; a3, a4, l5 inside"))
    return rows, issues


SPECS += [
    {**_OCR, "id": "GB/T 9116", "year": 2010, "iso": None, "vol": 2, "pages": [1640, 1642, 1656], "table": "10-2-64, 10-2-65 (with 10-2-40)", "family": "pipe_flange_joint",
     "title": "Slip-on steel pipe flanges with hub, PN designated", "title_zh": "带颈平焊钢制管法兰（PN 系列）",
     "description_zh": "表10-2-64/65 PN10、PN16 带颈平焊法兰 DN10~600：钢管外径 A（系列Ⅰ/Ⅱ）、法兰外径 D、螺栓孔中心圆 K、孔径 L、螺栓数 n 与规格、厚度 C、高度 H、颈部 N、r、内径 B（系列Ⅰ/Ⅱ），并附表10-2-40 突面直径 d 与高度 f1。按「DN50 PN16」查。",
     "description_en": "PN10 and PN16 slip-on flanges with hub DN10..600 of tables 10-2-64/65: pipe OD A (series I/II), flange D, bolt circle K, hole L, bolt count n and thread, thickness C, height H, hub N, r and bore B (series I/II), with the raised face d and f1 of table 10-2-40. Keyed 'DN50 PN16'.",
     "columns": {"designation": "'DN50 PN16'", "PN": "nominal pressure", "DN": "nominal size", "A_I": "pipe OD series I, mm", "A_II": "pipe OD series II, mm", "D": "flange OD, mm", "K": "bolt circle, mm",
                 "L": "bolt hole, mm", "n": "bolt count", "bolt": "bolt thread", "C": "flange thickness including f1, mm", "H": "height including f1, mm", "N_I": "hub OD series I, mm",
                 "N_II": "hub OD series II, mm", "r": "fillet, mm", "B_I": "bore series I, mm", "B_II": "bore series II, mm", "d": "raised face diameter (table 10-2-40), mm", "f1": "raised face height (table 10-2-40), mm"},
     "extract": slip_on_flanges},
    {**_OCR, "id": "GB/T 9112 raised face", "cites": "GB/T 9112", "year": 2010, "iso": None, "vol": 2, "pages": [1640], "table": "10-2-40", "family": "pipe_flange_joint",
     "title": "PN flange sealing faces: raised face diameter and height", "title_zh": "用 PN 标记的法兰密封面尺寸（突面）",
     "description_zh": "表10-2-40 DN10~600 各压力等级 PN2.5~≥PN40 的突面直径 d 与突面高度 f1，按「DN50」查。",
     "description_en": "Raised face diameter d for PN2.5..>=PN40 and height f1 by DN10..600 from table 10-2-40, keyed 'DN50'.",
     "columns": {"designation": "'DN50'", "DN": "nominal size", "d_PN2.5": "mm", "d_PN6": "mm", "d_PN10": "mm", "d_PN16": "mm", "d_PN25": "mm", "d_PN40": ">= PN40, mm", "f1": "raised face height, mm"},
     "extract": raised_faces},
    {**_OCR, "id": "GB/T 3737", "cites": "GB/T 3737 and GB/T 3740", "year": 2008, "iso": None, "vol": 5, "pages": [640, 641], "table": "21-8-28, 21-8-29", "family": "compression_fitting",
     "title": "Compression straight couplings and equal elbows", "title_zh": "卡套式直通管接头与弯通管接头",
     "description_zh": "表21-8-28（GB/T 3737 直通）与表21-8-29（GB/T 3740 弯通）LL、L、S 三个系列管子外径 4~42：最大工作压力、螺纹 D、通径 d1、L6、L6c、S、S1、a3、L7、L7c、l5、a4、S2。按「L12」查。",
     "description_en": "Straight couplings (GB/T 3737, table 21-8-28) and equal elbows (GB/T 3740, table 21-8-29) of series LL, L and S for tube OD 4..42: max pressure, thread D, bore d1, L6, L6c, S, S1, a3, L7, L7c, l5, a4 and S2. Keyed 'L12'.",
     "columns": {"designation": "series + tube OD", "series": "LL, L or S", "pmax": "max working pressure, MPa", "D0": "tube OD, mm", "D": "body thread", "d1": "bore, reference, mm",
                 "L6": "straight body length, mm", "L6c": "straight length with nuts, approx., mm", "S": "nut across flats, mm", "S1": "body hexagon across flats, mm", "a3": "reference, mm",
                 "L7": "elbow axis to body end, mm", "L7c": "elbow axis to nut end, approx., mm", "l5": "thread length, min, mm", "a4": "elbow axis to shoulder, reference, mm",
                 "S2_forged": "elbow body width, forged, min, mm", "S2_machined": "elbow body width, machined, max, mm"},
     "extract": compression_fittings},
]


def geneva_ratios(_pdf_dir, spec):
    rows, issues = [], []
    for _, c in _ocr_rows("4-2-70", None):
        beta = math.pi / c['slots']
        ok = abs(c['lambda'] - math.sin(beta)) < 5.1e-6 and abs(c['zeta'] - math.cos(beta)) < 5.1e-6
        rows.append(_flag({'designation': str(c['slots']), **c}, ok, issues, 'ratios agree with table 4-2-69'))
    return rows, issues


SPECS.append({**_OCR, 'id': 'Geneva ratios', 'vol': 1, 'pages': [1806], 'table': '4-2-70',
              'no_standard': True, 'family': 'geneva', 'title': 'External Geneva wheel ratios', 'title_zh': '外槽轮几何参数',
              'description_en': 'Crank and nominal wheel radii divided by centre distance for the eleven tabulated slot counts.',
              'description_zh': '表列十一种槽数对应的曲柄半径及槽轮名义半径与中心距之比。',
              'columns': {'designation': 'slot count', 'slots': 'radial slots', 'lambda': 'r/a', 'zeta': 'R/a'}, 'extract': geneva_ratios})

SPECS.extend(hoisting_specs(_ocr_rows, _flag))

def workshop_rows(_, spec):
    caption, std = spec['table'].split(',')[0], spec['cites'].split(' and ')[0]
    rows, issues = [], []
    for page, r in _ocr_rows(caption, std):
        if caption == '10-1-22':
            if page != 1587:
                continue
            r.update(next(c for p, c in _ocr_rows(caption, std) if p == 1588 and c['D'] == r['D']))
            r.update(next(c for _, c in _ocr_rows('10-1-5', 'JB/T 7270.5') if c['thread'] == r['thread'] and c['L'] == r['handle_L']))
            ok = r['d'] < r['d2'] < r['d3'] < r['D2'] < r['D1'] < r['D'] and r['l'] <= r['B'] < r['H']
        elif caption == '1-5-14':
            ok = r['A'] < r['Bmin'] <= r['Bmax'] < min(r['pitches']) and r['Cmin'] <= r['Cmax'] < r['Hmin'] <= r['Hmax']
        elif caption == '1-5-21':
            ok = abs(r['P'] - math.pi*r['m']) < 0.00051 and abs(r['h'] - (0.785*r['m']-0.414*r['r'])) < 0.001
        else:
            ok = r['d'] < r['D1'] < r['D2'] and r['t'] > 0 and r['l2'] > 0
        rows.append(_flag(dict(designation=str(r[spec['selector']]), **r), ok, issues, 'feature dimensions or mating series'))
    return rows, issues


for std, year, volume, pages, table, family, key, en, zh in [
    ('GB/T 158',1996,1,[461],'1-5-14','t_slot_table','A','Selected through T-slot sections and pitches','工作台通槽截面与槽距选列'),
    ('GB/T 6403.3',2008,1,[465],'1-5-21','knurled_knob','m','Knurl module, height, radius and pitch','滚花模数、高度、半径与节距'),
    ('GB/T 145',2001,1,[458],'1-5-8','shaft_ends','d','Selected type B protected centre holes','B 型带护锥中心孔选列'),
    ('JB/T 7273.3',1994,2,[1576,1587,1588],'10-1-22, 10-1-5','handwheel','D','Type B wheel and matching type A rotating grip, 16 x 160','B 型手轮与配套 A 型转动手柄，16×160'),
]:
    cites = std if family != 'handwheel' else 'JB/T 7273.3 and JB/T 7270.5'
    cols = {k:k for _, row in _ocr_rows(table.split(',')[0],std) for k in row}
    if family == 'handwheel':
        cols.update({k:k for _, row in _ocr_rows('10-1-5','JB/T 7270.5') for k in row})
    SPECS.append({**_OCR,'id':std,'cites':cites,'year':year,'vol':volume,'pages':pages,'table':table,'family':family,'selector':key,'title':en,'title_zh':zh,'description_en':en,'description_zh':zh,'columns':{'designation':key,**cols},'extract':workshop_rows})


def brake_rows(_pdf_dir, spec):
    rows, issues = [], []
    for _, c in _ocr_rows(spec["table"], spec.get("standard")):
        if spec["family"] == "disc_brake":
            if c["型号"] != spec["model"]:
                continue
            # Use the explicitly dimensioned marking example rather than splitting the printed H7 strings.
            n, hole = map(int, c["n×d1"].split("×φ"))
            r = dict(
                designation=c["型号"],
                bore_mm=spec["example_bore"],
                D=int(c["D"]),
                hub=int(c["D4"]),
                L=int(c["L"]),
                K=int(c["D2"]),
                pilot=int(c["D3(H8)"]),
                setback=float(c["b1"]),
                b=int(c["b"]),
                holes=n,
                hole_mm=hole,
            )
            ok = r["D"] > r["K"] + hole and r["K"] - hole > r["pilot"] > r["hub"] > r["bore_mm"] and r["L"] > r["b"]
        elif spec["family"] == "shoe_brake":
            r = c
            if "pin_pitch" in r:
                ok = (
                    r["pin_pitch"] > r["lower_width"] > r["fork_gap"]
                    and r["upper_end"] > r["upper_pin"] / 2
                    and r["lower_end"] > r["lower_pin"] / 2
                )
            elif "web" in r:
                ok = (
                    r["D"] > r["D1"] > r["D2"] + r["d2"]
                    and r["D2"] - r["d2"] > r["d1"] > r["bore_mm"]
                    and r["B"] > r["web"]
                )
            else:
                ok = (
                    r["D"] / 2 < r["h1"] < r["H"]
                    and r["K"] + r["d"] / 2 < min(r["G1"], r["G2"])
                    and r["i"] + r["d"] < r["F"]
                )
        else:
            r = c
            ok = (
                1 < r["od_min"] < r["od_max"]
                and 0 < r["id_min"] < r["id_max"] < 1
                and 0 < r["height_min"] < r["height_max"] <= 1
                and 0 < r["angle_min_deg"] < r["angle_max_deg"]
            )
        rows.append(_flag(r, ok, issues, "reviewed geometry constraints"))
    if not rows:
        raise ValueError(f"Missing transcription for {spec['id']}")
    return rows, issues


for family, title, zh, table, pages, cols, extra in [
    (
        "shoe_brake",
        "Brake wheel 200",
        "制动轮",
        "7-4-37",
        [786],
        "designation D B D1 D2 d1 d2 web bore_mm L holes",
        {"standard": "JB/ZQ 4389—2006", "cites": "JB/ZQ 4389", "year": 2006},
    ),
    (
        "shoe_brake",
        "Ed thruster pins",
        "推动器销孔",
        "7-4-29",
        [777, 778],
        "designation pin_pitch upper_pin lower_pin upper_width lower_width fork_gap upper_end lower_end",
        {"no_standard": True},
    ),
    (
        "shoe_brake",
        "YWZ4 drum brake",
        "电力液压块式制动器",
        "7-4-15",
        [754, 755],
        "designation thruster D h1 G1 G2 K i d F n b H release_mm",
        {"no_standard": True},
    ),
    (
        "jaw_clutch",
        "Rectangular jaw ratios",
        "矩形牙嵌离合器比例",
        "7-3-10",
        [622],
        "designation od_min od_max id_min id_max height_min height_max angle_min_deg angle_max_deg root_clearance_mm",
        {"no_standard": True},
    ),
    *[
        (
            "disc_brake",
            model + " mounting",
            "盘式制动器安装尺寸 " + model,
            table,
            pages,
            "designation bore_mm D hub L K pilot setback b holes hole_mm",
            dict(model=model, example_bore=bore, standard=std + "—2004", cites=std, year=2004),
        )
        for model, bore, std, table, pages in [
            ("QPZ5-3", 80, "JB/T 10469.1", "7-4-60", [812, 813]),
            ("QPBZ12-3", 200, "JB/T 10469.2", "7-4-61", [814, 815]),
            ("QPWZ8-2", 90, "JB/T 10469.3", "7-4-62", [815, 816]),
        ]
    ],
]:
    SPECS.append(
        {
            **_OCR,
            **extra,
            "id": title,
            "family": family,
            "title": title,
            "title_zh": zh,
            "description_en": title,
            "description_zh": zh,
            "vol": 2,
            "pages": pages,
            "table": table,
            "extract": brake_rows,
            "columns": {k: k for k in cols.split()},
        }
    )
