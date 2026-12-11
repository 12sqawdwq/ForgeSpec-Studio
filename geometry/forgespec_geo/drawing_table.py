"""Loads a confirmed drawing table (contract/drawing-table.schema.json) for the generators.

Only a table a person confirmed reaches geometry: status must be "confirmed" and the content digest must match, so a
draft or a table edited after confirmation is refused. The digest mirrors contentDigest in harness/src/core/drawings.ts.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

FORMAT = "forgespec.drawing-table/1"


class DrawingTableError(ValueError):
    pass


def _number(x: int | float) -> str:
    # JavaScript's JSON.stringify: integral values without ".0", others positional (no exponent) in this range.
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    if isinstance(x, float):
        text = format(Decimal(repr(x)), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(x)


def _canonical(v: Any) -> str:
    if isinstance(v, bool) or v is None:
        return json.dumps(v)
    if isinstance(v, (int, float)):
        return _number(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ",".join(_canonical(x) for x in v) + "]"
    return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{_canonical(v[k])}" for k in sorted(v)) + "}"


def content_digest(t: dict) -> str:
    rows = [
        {
            "id": r["id"], "drawing": r["drawing"], "feature": r["feature"], "nominal": r["nominal"], "unit": r["unit"],
            "quantity": r["quantity"], "tolerance": r["tolerance"], "fit": r.get("fit"), "thread": r.get("thread"),
            "reference": r["reference"],
        }
        for r in t["rows"]
    ]
    content = {
        "format": t["format"],
        "drawings": sorted(
            ({"number": d["number"], "sheet": d["sheet"], "generalTolerance": d["generalTolerance"], "image": d["image"]["sha256"]}
             for d in t["drawings"]),
            key=lambda d: f"{d['number']}\0{(d['sheet'] or {}).get('index', 0):04d}",
        ),
        "bom": sorted(
            ({"drawing": b["drawing"], "item": b["item"], "code": b["code"], "quantity": b["quantity"], "standard": b["standard"]}
             for b in t["bom"]),
            key=lambda b: f"{b['drawing']}\0{b['item']}",
        ),
        "rows": sorted(rows, key=lambda r: r["id"]),
        "fits": sorted(t["fits"], key=lambda f: f"{f['hole']}\0{f['shaft']}"),
        "gaps": sorted(({"id": g["id"], "kind": g["kind"], "drawing": g["drawing"]} for g in t["gaps"]), key=lambda g: g["id"]),
    }
    return "sha256:" + hashlib.sha256(_canonical(content).encode()).hexdigest()


def load_confirmed(path: str | Path) -> dict:
    t = json.loads(Path(path).read_text(encoding="utf-8"))
    if t.get("format") != FORMAT:
        raise DrawingTableError(f"{path}: not a {FORMAT} table")
    if t.get("status") != "confirmed" or not t.get("confirmation"):
        raise DrawingTableError(f"{path}: the drawing table is a draft; resolve its clarifications and confirm it first")
    if content_digest(t) != t["confirmation"]["contentDigest"]:
        raise DrawingTableError(f"{path}: values changed after confirmation; confirm the table again")
    return t
