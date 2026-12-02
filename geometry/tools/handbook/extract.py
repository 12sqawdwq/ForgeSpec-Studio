"""Extract standard tables from the Machinery Design Handbook (6th ed.) into the L1 library.

The handbook PDFs are not part of the repository. Run with PyMuPDF supplied on the fly so it never
becomes a project dependency:

    uv run --with pymupdf python tools/handbook/extract.py --pdf-dir /tmp/handbook [ids...]

Each spec in specs.py names the volume, pages and columns of one table; this module reads the
cells, splits the stacked values the handbook prints in one cell per column, and writes one JSON
file per standard under forgespec_geo/data/library/L1. Rows that fail a spec's checks are kept
with "status": "unverified" and listed in the file's "issues".
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE.parents[1] / "forgespec_geo" / "data" / "library" / "L1"
HANDBOOK = "机械设计手册（第六版）"

_doc_cache: dict[int, object] = {}


def norm(text: str | None) -> str:
    """NFKC plus the handbook's private-use decimal point and its hyphen and minus glyphs.
    Footnote marks (①②...) are dropped first: NFKC turns them into digits, so '2①' would read 21."""
    text = re.sub("[\u2460-\u2473]", "", text or "")
    text = unicodedata.normalize("NFKC", text).replace("\U001001b0", ".")
    return text.replace("⁃", "-").replace("−", "-")


def doc(pdf_dir: Path, vol: int):
    import fitz  # noqa: PLC0415 - optional tool dependency, supplied by `uv run --with pymupdf`

    if vol not in _doc_cache:
        _doc_cache[vol] = fitz.open(pdf_dir / f"v{vol}.pdf")
    return _doc_cache[vol]


def page_text(pdf_dir: Path, vol: int, page: int) -> str:
    return norm(doc(pdf_dir, vol)[page - 1].get_text())


def grid(pdf_dir: Path, vol: int, page: int, table: int = 0) -> list[list[list[str]]]:
    """Rows of a ruled table; each cell is the list of values stacked in it."""
    tabs = doc(pdf_dir, vol)[page - 1].find_tables(strategy="lines").tables
    if table >= len(tabs):
        return []
    return [[[v.strip() for v in norm(cell).split("\n") if v.strip()] for cell in row] for row in tabs[table].extract()]


def columns(pdf_dir: Path, vol: int, page: int, table: int = 0, data_row: int = -1) -> list[list[str]]:
    """The stacked values of one data row of a ruled table, one list per column."""
    return grid(pdf_dir, vol, page, table)[data_row]


def tol_units(values: list[str]) -> list[tuple[float, float] | None]:
    """Group a cell's tokens into (upper, lower) deviations: '±0.0125' is one unit, '+0.1' '0' another."""
    units: list[tuple[float, float] | None] = []
    i = 0
    while i < len(values):
        v = values[i].replace(" ", "")
        if v.startswith("±") and num(v[1:]) is not None:
            units.append((num(v[1:]), -num(v[1:])))
            i += 1
        elif i + 1 < len(values) and num(v) is not None and num(values[i + 1]) is not None:
            units.append((num(v), num(values[i + 1])))
            i += 2
        else:
            units.append(None)
            i += 1
    return units


def expand(row: list[list[str]], key: int, tol: set[int]) -> tuple[list[list], set[int]]:
    """Split one table row into data rows. The key column decides the count N; a column with N
    values (or N deviation pairs) aligns, a column with one value applies to every row, a blank
    column stays blank for fill-down, and any other count cannot be aligned and is returned."""
    n = len(row[key])
    out = [[None] * len(row) for _ in range(n)]
    unaligned: set[int] = set()
    for j, cell in enumerate(row):
        vals = tol_units(cell) if j in tol else cell
        if not vals:
            continue
        if len(vals) == n:
            for i in range(n):
                out[i][j] = vals[i]
        elif len(vals) == 1:
            for i in range(n):
                out[i][j] = vals[0]
        else:
            unaligned.add(j)
    return out, unaligned


def fill_down(rows: list[list], cols: set[int]) -> None:
    """Merged cells print once and leave the rows below blank; copy the value down."""
    last: dict[int, object] = {}
    for r in rows:
        for j in cols:
            if r[j] is None and j in last:
                r[j] = last[j]
            elif r[j] is not None:
                last[j] = r[j]


def num(text: str) -> float | None:
    """A plain number, or None for a dash or anything else."""
    m = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text.replace(" ", ""))
    return float(m.group()) if m else None


def write(spec: dict, rows: list[dict], issues: list[str]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    pages = f"{spec['pages'][0]}–{spec['pages'][-1]}" if len(spec["pages"]) > 1 else str(spec["pages"][0])
    std = f"{spec['id']}—{spec['year']}" if spec.get("year") else spec["id"]
    body = {
        "description": {"zh": spec["description_zh"], "en": spec["description_en"]},
        "source_note": {
            "zh": f"数据摘自{HANDBOOK}第 {spec['vol']} 卷第 {pages} 页「{spec['table']}」，" + ("手册未注明标准号" if spec.get("no_standard") else f"手册注明摘自 {std}")
                  + (f"，对应 {spec['iso']}" if spec.get("iso") else "")
                  + ("。该页 PDF 文字层为乱码，先按页图逐格视觉转录到 data/handbook/ocr/，再由 geometry/tools/handbook/extract.py 整理并校验"
                     if spec.get("from_ocr") else "。由 geometry/tools/handbook/extract.py 自动提取并校验")
                  + "；status 为 checked 表示全部行通过校验，unverified 的行系统不使用。",
            "en": f"Extracted from the Machinery Design Handbook, 6th ed. (Cheng Daxian), vol. {spec['vol']}, p. {pages}, table \"{spec['table']}\", "
                  + ("for which the handbook prints no standard number" if spec.get("no_standard") else f"which the handbook cites as {std}") + (f" (ISO counterpart: {spec['iso']})" if spec.get("iso") else "")
                  + (". The page's PDF text layer is garbled, so the table was transcribed cell by cell from page images into data/handbook/ocr/,"
                     " then assembled and checked by geometry/tools/handbook/extract.py" if spec.get("from_ocr") else ". Generated and checked by geometry/tools/handbook/extract.py")
                  + "; status \"checked\" means every row passed the checks, and rows marked \"unverified\" are never used.",
        },
        "id": spec["id"],
        "layer": "L1",
        "title": spec["title"],
        "title_zh": spec["title_zh"],
        "year": spec.get("year"),
        "iso": spec.get("iso"),
        "family": spec.get("family"),
        "key": spec["key"],
        "columns": spec["columns"],
        "source": {"handbook": HANDBOOK, "volume": spec["vol"], "pages": spec["pages"], "table": spec.get("table")},
        "status": "unverified" if issues else "checked",
        "issues": issues,
        "rows": rows,
    }
    path = OUT / (re.sub(r"[^a-z0-9.]+", "-", spec["id"].lower()).strip("-") + ".json")
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def main() -> None:
    import specs  # noqa: PLC0415 - sits next to this file

    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", type=Path, required=True)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    for spec in specs.SPECS:
        if a.ids and spec["id"] not in a.ids:
            continue
        rows, issues = spec["extract"](a.pdf_dir, spec)
        path = write(spec, rows, issues)
        print(f"{spec['id']}: {len(rows)} rows, {len(issues)} issues -> {path.relative_to(HERE.parents[1])}")
        for i in issues[:8]:
            print("   ", i)


if __name__ == "__main__":
    main()


def positioned_numbers(pdf_dir: Path, vol: int, page: int, decimals: int = 2) -> list[tuple[float, float, str]]:
    """Numbers on a page with their position, read character by character: (x of the first
    character, line y, text). Words whose numbers run together without a space ("0.960.81", the
    decimal point printed as a private glyph) are split into numbers with the table's number of
    decimals, or integers; a dash is kept as "—"."""
    out = []
    for block in doc(pdf_dir, vol)[page - 1].get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                chars = [(c["bbox"][0], c["bbox"][1], unicodedata.normalize("NFKC", c["c"])) for c in span["chars"]]
                text = "".join("." if not (ch.isascii() or ch == "—") else ch for _, _, ch in chars)
                for m in re.finditer(rf"\d\.\d{{{decimals}}}|\d+\.\d{{{decimals}}}|\d+|—", text):
                    x, y, _ = chars[m.start()]
                    out.append((x, round(span["bbox"][1], 1), m.group()))
    return out
