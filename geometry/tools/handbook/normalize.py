"""Second pass over the raw L1 tables, still without any model: name columns and split rows.

For every ruled table in forgespec_geo/data/handbook/<layer>/*.json this adds `normalized`:
- columns: one label per column, the header rows joined top to bottom. A header cell left empty
  by a merged cell above the bottom header row takes the label to its left.
- rows: data rows as lists, one value per column. The handbook often prints many rows in one cell
  stack; a row whose filled cells all hold either N values or one value is split into N rows
  (single values repeat), and a cell left empty stays null. Other rows cannot be split safely and
  are kept whole in `unaligned` with their row index.

Nothing is fixed up or guessed beyond that; tier 2 specs (specs.py) still decide units, keys and
checks before the system reads a table.

    python tools/handbook/normalize.py [--layer L1]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from raw import dump  # noqa: E402 - sits next to this file


def labels(head: list[list[list[str]]], width: int) -> list[str]:
    grid = [[" ".join(c) for c in r] + [""] * (width - len(r)) for r in head]
    for r in grid[:-1]:
        for j in range(1, width):
            if not r[j]:
                r[j] = r[j - 1]
    out = []
    for j in range(width):
        parts: list[str] = []
        for r in grid:
            if r[j] and r[j] not in parts:
                parts.append(r[j])
        out.append(" / ".join(parts))
    return out


DEV = re.compile(r"^(?:[+\-]\d+(?:\.\d+)?|0)$")


def pairs(cell: list[str]) -> list[str] | None:
    """A cell of stacked limit deviations ('+0.075', '0', ...) as 'upper/lower' pairs, else None."""
    toks = [t.replace(" ", "") for t in cell]
    if len(toks) < 2 or len(toks) % 2 or not all(DEV.match(t) for t in toks):
        return None
    out = [f"{a}/{b}" for a, b in zip(toks[::2], toks[1::2])]
    return out if all(float(a) >= float(b) for a, b in zip(toks[::2], toks[1::2])) else None


def _split(row: list[list[str]]) -> list[list[str | None]] | None:
    counts = {len(c) for c in row if c}
    n = max(counts, default=0)
    if n == 0 or not counts <= {1, n}:
        return None
    return [[(c[i] if len(c) == n else c[0]) if c else None for c in row] for i in range(n)]


def split(row: list[list[str]]) -> list[list[str | None]] | None:
    """Split a stacked row. Deviation pairs count as one value when that makes the counts agree,
    so '+0.075 0' under a single size stays one row instead of two."""
    paired = [pairs(c) or c for c in row]
    if paired != row:
        got = _split(paired)
        if got is not None:
            return got
    return _split(row)


def normalize(table: dict) -> dict:
    rows = table["rows"]
    width = max(len(r) for r in rows)
    h = table["header_rows"]
    if h == len(rows):
        # Numeric-header detection cannot identify the boundary in prose rule tables.
        return {
            "columns": [""] * width,
            "rows": [],
            "unaligned": [{"row": i, "cells": r} for i, r in enumerate(rows)],
        }
    out, bad = [], []
    for i, r in enumerate(rows[h:], h):
        got = split(r + [[]] * (width - len(r)))
        if got is None:
            bad.append({"row": i, "cells": r})
        else:
            out += got
    return {"columns": labels(rows[:h], width), "rows": out, "unaligned": bad}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layer", default="L1")
    a = ap.parse_args()
    folder = HERE.parents[1] / "forgespec_geo" / "data" / "handbook" / a.layer
    tables = rows = unaligned = clean = 0
    for f in sorted(folder.glob("*.json")):
        b = json.loads(f.read_text(encoding="utf-8"))
        file_bad = 0
        for s in b["segments"]:
            for t in s.get("tables", []):
                t["normalized"] = n = normalize(t)
                tables += 1
                rows += len(n["rows"])
                unaligned += len(n["unaligned"])
                file_bad += len(n["unaligned"])
        clean += b["status"] == "ruled" and not file_bad
        f.write_text(dump(b), encoding="utf-8")
    print(f"{tables} ruled tables: {rows} data rows, {unaligned} rows kept whole; {clean} handbook tables split without a leftover")


if __name__ == "__main__":
    main()
