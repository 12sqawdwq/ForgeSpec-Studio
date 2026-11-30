"""Tier 1 of the L1 library: every L1 table of the Machinery Design Handbook (6th ed.) saved as it is
printed, with no model involved.

For each table that inventory.csv puts in a layer (default L1), the caption 表x-x-x is located on its
page, the ruled tables below it are read cell by cell, and the pages that follow are added while
they open with 续表 and until the next caption. A cell keeps the values stacked in it as a list, so
nothing is reinterpreted at this stage. A table printed without rules is saved as its text lines.
Tier 2 (specs.py + extract.py) turns a raw table into named, checked columns the system uses.

    uv run --no-project --with pymupdf python tools/handbook/raw.py --pdf-dir /tmp/handbook [--layer L1]

Writes forgespec_geo/data/handbook/<layer>/<table>.json, adds the column `raw` to inventory.csv and
regenerates docs/handbook-coverage.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEO = HERE.parents[1]
CSV = HERE / "inventory.csv"
CAP = re.compile(r"^表\s*(\d+-\d+-\d+)(.*)$")
REF_START = set("。.,，;；:：、~～或及中为见给摘与和")
REF_PUNCT = set(",，。;；")
CAPTION_MIN_SIZE = 8.3  # captions print at 8.8 pt; table numbers cited inside cells at 7.8 pt
CAPTION_SEARCH = 6  # pages after the inventory page searched when it recorded a cross-reference
NUM = re.compile(r"^[+\-±]?\d+(?:\.\d+)?$")
MAX_PAGES = 40  # longest continuation accepted; longer runs are cut and reported


def norm(s: str | None) -> str:
    """Same normalisation as extract.norm: footnote marks out first, then NFKC and the handbook glyphs."""
    s = unicodedata.normalize("NFKC", re.sub("[\u2460-\u2473]", "", s or "")).replace("\U001001b0", ".")
    return s.replace("⁃", "-").replace("−", "-")


def lines(page) -> list[tuple[float, float, str, float]]:
    """(y, x, text, largest font size) of every text line, top to bottom."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = norm("".join(s["text"] for s in l["spans"])).strip()
            if t:
                out.append((l["bbox"][1], l["bbox"][0], t, max(s["size"] for s in l["spans"])))
    return sorted(out)


def caption(t: str) -> str | None:
    """Table number of a caption line. Running text that cites a table ("表2-2-46给出了…",
    "表1-1-109。", "表13-1-33~表13-1-39…") is not a caption; a title may follow the number."""
    m = CAP.match(t)
    if not m:
        return None
    rest = m[2]
    if not rest or rest[0].isspace():
        return m[1]
    if rest[0] in REF_START or REF_PUNCT & set(rest):
        return None
    return m[1]


def markers(ls) -> list[tuple[float, float, str]]:
    """Captions (table number) and 续表 marks on a page, top to bottom."""
    out = []
    for y, x, t, size in ls:
        k = caption(t) if size >= CAPTION_MIN_SIZE else None
        if k:
            out.append((y, x, k))
        if t.startswith("续表"):
            out.append((y, x, "续表"))
    return out


def band(mk, y0: float, x0: float) -> tuple[float, float, float]:
    """Where a caption's table can be: (y end, x start, x end). Captions printed on the same line
    are tables side by side, so each owns the strip up to the next caption to its right, and
    the table ends at the next caption below that is not on its line."""
    mates = [x for y, x, k in mk if abs(y - y0) < 3 and x > x0 + 20]
    below = [y for y, x, k in mk if y > y0 + 3 and k != "续表"]
    return (below[0] if below else 1e9), x0 - 20, (min(mates) - 5 if mates else 1e9)


def cells(t) -> list[list[list[str]]]:
    return [[[v.strip() for v in norm(c).split("\n") if v.strip()] for c in row] for row in t.extract()]


def header_rows(rows: list[list[list[str]]]) -> int:
    """Leading rows where fewer than half the filled cells start with a number: a hint for tier 2."""
    n = 0
    for r in rows:
        filled = [c for c in r if c]
        if filled and sum(bool(NUM.match(c[0].replace(" ", ""))) for c in filled) * 2 >= len(filled):
            break
        n += 1
    return n


_tables: dict[tuple[str, int], list] = {}


def page_tables(page) -> list:
    """find_tables is the slow step; a page holding several captions is read once."""
    key = (page.parent.name, page.number)
    if key not in _tables:
        _tables.clear()
        _tables[key] = page.find_tables(strategy="lines").tables
    return _tables[key]


def segment(page, y0: float, y1: float, x0: float, x1: float, ls) -> dict:
    tabs = [t for t in page_tables(page) if y0 - 5 <= t.bbox[1] < y1 and x0 <= t.bbox[0] < x1]
    if tabs:
        return {"page": page.number + 1, "tables": [{"header_rows": header_rows(r := cells(t)), "rows": r} for t in tabs]}
    return {"page": page.number + 1, "text": [t for y, x, t, _ in ls if y0 + 3 < y < y1 and x0 <= x < x1]}


def extract(job: tuple[str, int, list[dict]]) -> list[tuple[dict, dict]]:
    import fitz  # noqa: PLC0415 - optional tool dependency, supplied by `uv run --with pymupdf`

    pdf_dir, vol, rows = job
    doc = fitz.open(Path(pdf_dir) / f"v{vol}.pdf")
    out = []
    for r in rows:
        at = None
        for p in range(int(r["page"]), min(int(r["page"]) + CAPTION_SEARCH, len(doc)) + 1):
            ls = lines(doc[p - 1])
            mk = markers(ls)
            at = next(((y, x) for y, x, k in mk if k == r["table"]), None)
            if at:
                break
        if at is None:
            # The inventory page can be a far-away cross-reference: accept a caption elsewhere
            # in the volume only when it is the single one with this number.
            hits = [q for q in range(1, len(doc) + 1)
                    if any(k == r["table"] for _, _, k in markers(lines(doc[q - 1])))]
            if len(hits) == 1:
                p = hits[0]
                ls = lines(doc[p - 1])
                mk = markers(ls)
                at = next((y, x) for y, x, k in mk if k == r["table"])
        if at is None:
            out.append((r, {"error": "caption not found on its page"}))
            continue
        y1, x0, x1 = band(mk, *at)
        segs = [segment(doc[p - 1], at[0], y1, x0, x1, ls)]
        ended = y1 < 1e9
        note = None
        q = p
        while not ended:
            q += 1
            if q > len(doc) or q - p > MAX_PAGES:
                note = f"continuation cut after {MAX_PAGES} pages"
                break
            ls = lines(doc[q - 1])
            mk = markers(ls)
            if not mk or mk[0][2] != "续表":
                break
            y1, x0, x1 = band(mk, mk[0][0], mk[0][1])
            ended = y1 < 1e9
            segs.append(segment(doc[q - 1], mk[0][0], y1, -1e9 if x1 == 1e9 else x0, x1, ls))
        out.append((r, {"segments": segs, "note": note, "page": segs[0]["page"]}))
    return out


def body(r: dict, got: dict) -> dict:
    pages = [s["page"] for s in got["segments"]]
    span = f"{pages[0]}–{pages[-1]}" if len(pages) > 1 else str(pages[0])
    title = r["title"] or r["inferred_title"]
    stds = [s for s in r["standards"].split("; ") if s]
    nrows = sum(len(t["rows"]) for s in got["segments"] for t in s.get("tables", []))
    return {
        "description": {
            "zh": f"《机械设计手册》表 {r['table']}「{title}」的原样数据（{r['part']} / {r['chapter']}）。第一级原始数据：按印刷版式逐格保存，单元格内堆叠的多个值保留为列表，尚未命名列、未做校验，系统不直接使用。",
            "en": f"Handbook table {r['table']} \"{title}\" as printed ({r['part']} / {r['chapter']}). Tier 1 raw data: cells kept as printed, stacked values as lists, columns not yet named or checked; the system does not read it directly.",
        },
        "source_note": {
            "zh": f"数据摘自机械设计手册（第六版）第 {r['volume']} 卷第 {span} 页表 {r['table']}"
            + (f"，手册注明依据 {'、'.join(stds)}" if stds else "，手册未注明标准号")
            + "。由 geometry/tools/handbook/raw.py 自动提取，未经模型处理。",
            "en": f"Machinery Design Handbook, 6th ed. (Cheng Daxian), vol. {r['volume']}, p. {span}, table {r['table']}"
            + (f", citing {', '.join(stds)}" if stds else ", no standard cited")
            + ". Extracted by geometry/tools/handbook/raw.py without any model.",
        },
        "table": r["table"],
        "layer": r["layer"],
        "tier": "raw",
        "title": title,
        "standards": stds,
        "source": {"volume": int(r["volume"]), "pages": pages, "part": r["part"], "chapter": r["chapter"], "section": r["section"]},
        "status": "ruled" if nrows else "text_only",
        "note": got["note"],
        "segments": got["segments"],
    }


def dump(b: dict) -> str:
    """Indented header, one table row per line, so a diff shows changed rows."""
    head = json.dumps({k: v for k, v in b.items() if k != "segments"}, ensure_ascii=False, indent=1)[:-2]
    segs = []
    for s in b["segments"]:
        if "text" in s:
            segs.append(json.dumps(s, ensure_ascii=False))
            continue
        ts = []
        for t in s["tables"]:
            rows = ",\n     ".join(json.dumps(x, ensure_ascii=False) for x in t["rows"])
            norm_part = ""
            if "normalized" in t:
                n = t["normalized"]
                recs = ",\n      ".join(json.dumps(x, ensure_ascii=False) for x in n["rows"])
                bad = ",\n      ".join(json.dumps(x, ensure_ascii=False) for x in n["unaligned"])
                norm_part = (f',\n    "normalized": {{"columns": {json.dumps(n["columns"], ensure_ascii=False)},\n     "rows": [\n      {recs}],'
                             f'\n     "unaligned": [\n      {bad}]}}')
            ts.append(f'{{"header_rows": {t["header_rows"]}, "rows": [\n     {rows}]{norm_part}}}')
        segs.append(f'{{"page": {s["page"]}, "tables": [\n   ' + ",\n   ".join(ts) + "]}")
    return head + ',\n "segments": [\n  ' + ",\n  ".join(segs) + "]\n}\n"


def report(rows: list[dict]) -> None:
    order = ["L1", "L2", "L3", "L4", "L5", "vendor", "other"]
    parts: dict[str, dict[str, list[int]]] = defaultdict(dict)
    for r in rows:
        c = parts[r["part"]].setdefault(r["layer"], [0, 0])
        c[0] += 1
        c[1] += r.get("raw") in ("ruled", "text_only")
    tot = {k: [sum(p.get(k, [0, 0])[i] for p in parts.values()) for i in range(2)] for k in order}
    def fmt(c):
        return f"{c[1]} / {c[0]}" if c else ""
    std = sum(r["standard_based"] == "True" for r in rows)
    ruled = sum(r.get("raw") == "ruled" for r in rows if r["layer"] == "L1")
    text = sum(r.get("raw") == "text_only" for r in rows if r["layer"] == "L1")
    failed = [r["table"] for r in rows if r["layer"] == "L1" and r.get("raw", "").startswith("error")]
    out = [
        "# Handbook coverage",
        "",
        "Detected numbered tables in the Machinery Design Handbook (6th ed.), provisionally sorted into library layers. The per-table list with page, title, cited standards and layer is `geometry/tools/handbook/inventory.csv`, built by `inventory.py`; layers were proposed by `classify.py` from each table's title, section and first lines and are open for review.",
        "",
        "Scope: automatically detected numbered tables and provisional layer assignments. Whole-book coverage is not verified. Vendor/other candidates still require review; figures and prose rules are not systematically captured. See [review inventory](handbook-review/tables.csv), [quality flags](handbook-review/issues.csv), and [unassigned candidates](handbook-review/unassigned.csv).",
        "",
        "Two tiers. Raw (tier 1, `raw.py`, no model): the table as printed, cell by cell, under `geometry/forgespec_geo/data/handbook/<layer>/`. Library (tier 2, `specs.py`): named and checked columns under `geometry/forgespec_geo/data/library/`, the only tier the system reads.",
        "",
        f"Detected tables: {len(rows)}; model-labelled standard-based candidates: {std} (unverified). L1 extraction statuses: {ruled} with detected table grids, {text} text-only, {len(failed)} extraction errors. These statuses do not establish completeness or numerical correctness.",
        "",
        "Cells read `raw files / candidate tables`. Historical page-based library counts were removed because they matched unrelated tables on the same page. Six curated library files exist; this is not an engineering approval count.",
        "",
        "| Part | " + " | ".join(order) + " |",
        "|" + "---|" * (len(order) + 1),
        *(f"| {p} | " + " | ".join(fmt(parts[p].get(k)) for k in order) + " |" for p in parts),
        "| **Total** | " + " | ".join(f"**{fmt(tot[k])}**" for k in order) + " |",
        "",
    ]
    (GEO.parent / "docs" / "handbook-coverage.md").write_text("\n".join(out), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--layer", default="L1")
    ap.add_argument("tables", nargs="*")
    a = ap.parse_args()
    rows = list(csv.DictReader(CSV.open(encoding="utf-8")))
    todo = [r for r in rows if r["layer"] == a.layer and (not a.tables or r["table"] in a.tables)]
    by_vol: dict[int, list[dict]] = defaultdict(list)
    for r in todo:
        by_vol[int(r["volume"])].append(r)
    jobs = [(a.pdf_dir, v, rs[i::2]) for v, rs in by_vol.items() for i in range(2)]
    outdir = GEO / "forgespec_geo" / "data" / "handbook" / a.layer
    outdir.mkdir(parents=True, exist_ok=True)
    status, pages = {}, {}
    with Pool(4) as pool:
        for done in pool.imap_unordered(extract, jobs):
            for r, got in done:
                if "error" in got:
                    status[r["table"]] = "error: " + got["error"]
                    continue
                b = body(r, got)
                (outdir / f"{r['table']}.json").write_text(dump(b), encoding="utf-8")
                status[r["table"]] = b["status"]
                pages[r["table"]] = str(got["page"])
    fields = list(rows[0]) + ([] if "raw" in rows[0] else ["raw"])
    for r in rows:
        r["raw"] = status.get(r["table"], r.get("raw", ""))
        r["page"] = pages.get(r["table"], r["page"])
    with CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fields)
        w.writeheader()
        w.writerows(rows)
    report(rows)
    counts = defaultdict(int)
    for s in status.values():
        counts[s.split(":")[0]] += 1
    print(len(todo), "tables:", dict(counts))


if __name__ == "__main__":
    main()
