"""Propose a layer for every table in inventory.csv with DeepSeek, for human review.

Reads tools/handbook/inventory.csv, sends tables in batches with their part, chapter, section, title,
cited standards and the first lines under the caption, and writes the columns `layer`,
`standard_based`, `inferred_title` and `reason` back into the CSV. Answers are cached in
classify-cache.json next to this file (not in git), so a rerun only asks for missing tables.

    DEEPSEEK_API_KEY=... python tools/handbook/classify.py
"""

from __future__ import annotations

import csv
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV = HERE / "inventory.csv"
CACHE = HERE / "classify-cache.json"
BATCH = 40
LAYERS = ("L1", "L2", "L3", "L4", "L5", "vendor", "other")

PROMPT = """You sort the numbered tables of the Chinese Machinery Design Handbook (机械设计手册, 6th ed.) into the layers of a CAD standards library.

Layers:
- L1: standard data. Dimensions, size series, tolerances and deviations, accuracy grades, surface roughness values, material grades and properties, thread and fastener and bearing and key and seal dimensions, preferred numbers. Any table whose rows are sizes or grades from a GB/GB/T/JB/T or ISO standard, or a standard-like size series.
- L2: standard-part selection and pairing rules. How to choose a bearing fit, a bolt grade, a key for a shaft, a coupling for a torque, a chain or belt for a power; allowable values used to pick a standard part.
- L3: custom-part design rules. Manufacturability and structural elements of castings, forgings, weldments, machined, sheet-metal and plastic parts; minimum walls, radii, draft, hole spacing, achievable accuracy of a process.
- L4: connection and transmission design. Calculation methods, coefficients and allowable stresses for bolted, interference, keyed, welded joints, gears, chains, belts, shafts, springs, bearings life.
- L5: assembly. Assembly process rules, assembly structure dos and don'ts, fits in assembled units, assembly sequence, worked design examples of whole units.
- vendor: a manufacturer's product catalogue (model numbers, product series, outline and mounting dimensions of a company's products) rather than a standard.
- other: explanatory or general material: symbols, units and conversions, mathematics, physics constants, glossaries, comparison of foreign standards, faults and remedies, history.

For each table answer:
- layer: one of L1, L2, L3, L4, L5, vendor, other
- standard_based: true when the table's values come from a national, industry or ISO standard (cited or evident), else false
- title: the table's subject in Chinese, at most 30 characters, from its title or, when empty, from the section and context
- reason: at most 12 Chinese characters

Return only JSON: {"tables": [{"table": "6-1-180", "layer": "L1", "standard_based": true, "title": "...", "reason": "..."}, ...]} with one entry per input table, in order."""


def ask(batch: list[dict]) -> list[dict]:
    lines = [
        json.dumps({k: r[k] for k in ("table", "part", "chapter", "section", "title", "standards", "context")}, ensure_ascii=False)
        for r in batch
    ]
    body = {
        "model": "deepseek-flash",
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(lines)}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}", "Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.load(resp)
            got = json.loads(data["choices"][0]["message"]["content"])["tables"]
            want = {r["table"] for r in batch}
            good = [g for g in got if g.get("table") in want and g.get("layer") in LAYERS]
            if len(good) == len(batch):
                return good
        except Exception as exc:  # noqa: BLE001 - a failed batch is retried, then left for the next run
            print("batch failed:", exc, file=sys.stderr)
    return []


def main() -> None:
    rows = list(csv.DictReader(CSV.open(encoding="utf-8")))
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    todo = [r for r in rows if r["table"] not in cache]
    batches = [todo[i : i + BATCH] for i in range(0, len(todo), BATCH)]
    print(f"{len(rows)} tables, {len(todo)} to classify in {len(batches)} batches")
    with ThreadPoolExecutor(8) as pool:
        for n, answer in enumerate(pool.map(ask, batches), 1):
            for a in answer:
                cache[a["table"]] = {k: a.get(k) for k in ("layer", "standard_based", "title", "reason")}
            if n % 10 == 0 or n == len(batches):
                CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                print(f"  {n}/{len(batches)} batches")
    fields = [f for f in rows[0] if f not in ("layer", "standard_based", "inferred_title", "reason")]
    with CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, [*fields, "layer", "standard_based", "inferred_title", "reason"])
        w.writeheader()
        for r in rows:
            c = cache.get(r["table"], {})
            w.writerow({**{f: r[f] for f in fields}, "layer": c.get("layer", ""), "standard_based": c.get("standard_based", ""),
                        "inferred_title": c.get("title", ""), "reason": c.get("reason", "")})
    missing = sum(1 for r in rows if r["table"] not in cache)
    print("missing:", missing)
    report(rows, cache)


def report(rows: list[dict], cache: dict) -> None:
    """docs/handbook-coverage.md: tables per handbook part and layer, and how many are extracted."""
    order = ["L1", "L2", "L3", "L4", "L5", "vendor", "other", ""]
    parts: dict[str, dict[str, list[int]]] = {}
    for r in rows:
        layer = cache.get(r["table"], {}).get("layer", "")
        cell = parts.setdefault(r["part"], {}).setdefault(layer, [0, 0])
        cell[0] += 1
        cell[1] += r["extracted"] == "yes"
    total = {k: [sum(p.get(k, [0, 0])[i] for p in parts.values()) for i in (0, 1)] for k in order}
    std = sum(1 for r in rows if cache.get(r["table"], {}).get("standard_based") is True)
    std_l1 = sum(1 for r in rows if cache.get(r["table"], {}).get("standard_based") is True and cache.get(r["table"], {}).get("layer") == "L1")
    head = "| Part | " + " | ".join(k or "unclassified" for k in order) + " |"
    lines = [
        "# Handbook coverage",
        "",
        "Every numbered table in the Machinery Design Handbook (6th ed.), sorted into library layers. Generated by `geometry/tools/handbook/inventory.py` and `classify.py`; the per-table list with page, title, cited standards and the proposed layer is `geometry/tools/handbook/inventory.csv`. Layers are proposed by DeepSeek from each table's title, section and first lines, and are for review, not final.",
        "",
        "Scope decided on 2026-11-30: every standard-based table is collected; vendor catalogues are listed but not extracted. A layer is complete when its standard-based tables are extracted and checked, or listed with the reason they are not.",
        "",
        f"Tables: {len(rows)}. Standard-based: {std}, of which L1: {std_l1}. Cells read `extracted / tables`.",
        "",
        head,
        "|" + "---|" * (len(order) + 1),
        *(f"| {p} | " + " | ".join(f"{c[1]} / {c[0]}" if (c := parts[p].get(k)) else "" for k in order) + " |" for p in parts),
        "| **Total** | " + " | ".join(f"**{total[k][1]} / {total[k][0]}**" for k in order) + " |",
        "",
    ]
    (HERE.parents[2] / "docs" / "handbook-coverage.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
