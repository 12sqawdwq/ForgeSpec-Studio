"""The standards database: every source of the five-layer standards library compiled into one SQLite
file for queries. The reviewed sources stay as files in git; this database is a build product next
to them (ignored by git) and is rebuilt from them at any time.

Sources:
- data/handbook/<layer>/*.json: handbook tables as printed (tier 1, candidates), one per table
- tools/handbook/inventory.csv: tables whose extraction failed, so none goes missing
- docs/handbook-review/layer-review.csv: layer decisions from the layer review, when present
- docs/handbook-review/issues.csv: extraction quality flags
- data/library/<layer>/*.json: named and checked datasets (tier 2, see library.py)
- data/rules/*.json: design, joint and scheme rules (see rules/)

    python -m forgespec_geo.standards_db build   # compile now
    python -m forgespec_geo.standards_db stats   # counts per layer and review status
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import library, rules

DATA = Path(__file__).with_name("data")
GEO = DATA.parents[1]
HANDBOOK = DATA / "handbook"
INVENTORY = GEO / "tools" / "handbook" / "inventory.csv"
REVIEW_DIR = GEO.parent / "docs" / "handbook-review"
DB = DATA / "standards.sqlite"

RULE_LAYER = {"standard_data": "L1", "standard_part": "L2", "custom_part": "L3", "joint": "L4", "scheme": "L5"}
STD = re.compile(r"^(.+?)(?:—(\d{4}))?$")

SCHEMA = """
CREATE TABLE source_table (            -- one handbook table
    id TEXT PRIMARY KEY,               -- handbook table number, e.g. 6-1-180
    layer TEXT NOT NULL,               -- L1..L5, vendor or other
    layer_basis TEXT NOT NULL,         -- classifier | layer_review
    layer_confidence TEXT,             -- from the layer review: high | medium | low
    review_status TEXT NOT NULL DEFAULT 'candidate',  -- candidate | verified | rejected
    title TEXT, volume INTEGER, pages TEXT, part TEXT, chapter TEXT, section TEXT,
    extraction TEXT NOT NULL,          -- ruled | text_only | failed
    file TEXT                          -- path of the raw JSON, null when extraction failed
);
CREATE TABLE standard (                -- a standard cited anywhere
    code TEXT PRIMARY KEY,             -- e.g. GB/T 276
    years TEXT                         -- editions cited, comma separated
);
CREATE TABLE citation (table_id TEXT REFERENCES source_table(id), standard_code TEXT REFERENCES standard(code),
    PRIMARY KEY (table_id, standard_code));
CREATE TABLE source_block (            -- one ruled table block on one page
    table_id TEXT REFERENCES source_table(id), block INTEGER, page INTEGER,
    columns TEXT,                      -- JSON list of column labels
    PRIMARY KEY (table_id, block));
CREATE TABLE raw_row (                 -- one row of a block; aligned rows hold one value per column
    table_id TEXT, block INTEGER, idx INTEGER, aligned INTEGER, data TEXT,
    FOREIGN KEY (table_id, block) REFERENCES source_block(table_id, block));
CREATE INDEX raw_row_table ON raw_row (table_id, block);
CREATE TABLE issue (table_id TEXT REFERENCES source_table(id), issue TEXT);
CREATE TABLE dataset (                 -- tier 2: named, checked columns the system reads
    id TEXT PRIMARY KEY, layer TEXT, title_zh TEXT, iso TEXT, key TEXT, status TEXT,
    columns TEXT, source TEXT, file TEXT);
CREATE TABLE data_row (dataset_id TEXT REFERENCES dataset(id), key TEXT, status TEXT, data TEXT);
CREATE INDEX data_row_key ON data_row (dataset_id, key);
CREATE TABLE rule (                    -- design, joint and scheme rules
    id TEXT PRIMARY KEY, layer TEXT, kind TEXT, summary_zh TEXT, priority INTEGER,
    basis_source TEXT, gb TEXT, iso TEXT, clause TEXT, confidence INTEGER,
    body TEXT);                        -- the whole rule as JSON
CREATE TABLE review (                  -- every review decision, newest last
    object_type TEXT, object_id TEXT, field TEXT, value TEXT, reviewer TEXT, note TEXT);
CREATE VIRTUAL TABLE search USING fts5(table_id UNINDEXED, title, body, tokenize='trigram');
"""


def _csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _handbook(con: sqlite3.Connection) -> None:
    years: dict[str, set[str]] = {}
    cites: set[tuple[str, str]] = set()
    for f in sorted(HANDBOOK.glob("*/*.json")):
        if f.parent.name == "ocr":  # raw page transcriptions, not inventory tables; datasets are built from them
            continue
        b = json.loads(f.read_text(encoding="utf-8"))
        s = b["source"]
        con.execute(
            "INSERT INTO source_table (id, layer, layer_basis, title, volume, pages, part, chapter, section, extraction, file)"
            " VALUES (?,?,'classifier',?,?,?,?,?,?,?,?)",
            (b["table"], b["layer"], b["title"], s["volume"], json.dumps(s["pages"]), s["part"], s["chapter"], s["section"],
             b["status"], f.relative_to(DATA).as_posix()),
        )
        for code in b["standards"]:
            base, year = STD.match(code).groups()
            years.setdefault(base, set()).update([year] if year else [])
            cites.add((b["table"], base))
        body, block = [s["chapter"], s["section"]], 0
        for seg in b["segments"]:
            body += seg.get("text", [])
            for t in seg.get("tables", []):
                n = t.get("normalized", {"columns": [], "rows": [], "unaligned": []})
                con.execute("INSERT INTO source_block VALUES (?,?,?,?)",
                            (b["table"], block, seg["page"], json.dumps(n["columns"], ensure_ascii=False)))
                con.executemany("INSERT INTO raw_row VALUES (?,?,?,1,?)",
                                [(b["table"], block, i, json.dumps(r, ensure_ascii=False)) for i, r in enumerate(n["rows"])])
                con.executemany("INSERT INTO raw_row VALUES (?,?,?,0,?)",
                                [(b["table"], block, u["row"], json.dumps(u["cells"], ensure_ascii=False)) for u in n["unaligned"]])
                body += n["columns"]
                block += 1
        con.execute("INSERT INTO search VALUES (?,?,?)", (b["table"], _squeeze(b["title"]), _squeeze(" ".join(body))))
    con.executemany("INSERT INTO standard VALUES (?, ?)", [(c, ",".join(sorted(y)) or None) for c, y in sorted(years.items())])
    con.executemany("INSERT INTO citation VALUES (?, ?)", sorted(cites))
    for r in _csv(INVENTORY):
        if r.get("raw", "").startswith("error"):
            con.execute(
                "INSERT INTO source_table (id, layer, layer_basis, title, volume, pages, part, chapter, section, extraction)"
                " VALUES (?,?,'classifier',?,?,?,?,?,?,'failed')",
                (r["table"], r["layer"], r["title"] or r["inferred_title"], int(r["volume"]), json.dumps([int(r["page"])]),
                 r["part"], r["chapter"], r["section"]),
            )


def _reviews(con: sqlite3.Connection, layer_review: Path) -> None:
    for r in _csv(REVIEW_DIR / "issues.csv"):
        con.execute("INSERT INTO issue VALUES (?, ?)", (r["table"], r["issue"]))
    for r in _csv(layer_review):
        hit = con.execute("UPDATE source_table SET layer = ?, layer_basis = 'layer_review', layer_confidence = ? WHERE id = ?",
                          (r["new_layer"], r["confidence"], r["table"])).rowcount
        if not hit:
            raise ValueError(f"{layer_review.name}: unknown table {r['table']}")
        con.execute("INSERT INTO review VALUES ('source_table', ?, 'layer', ?, ?, ?)",
                    (r["table"], r["new_layer"], r.get("reviewer") or "layer_review", r["reason"]))


def _curated(con: sqlite3.Connection) -> None:
    for f in library.files():
        s = library.load(f)
        con.execute("INSERT INTO dataset VALUES (?,?,?,?,?,?,?,?,?)",
                    (s["id"], s["layer"], s["title_zh"], s.get("iso"), s["key"], s["status"],
                     json.dumps(s["columns"], ensure_ascii=False), json.dumps(s["source"], ensure_ascii=False),
                     f.relative_to(DATA).as_posix()))
        con.executemany("INSERT INTO data_row VALUES (?,?,?,?)",
                        [(s["id"], str(r.get(s["key"])), r.get("status", s["status"]), json.dumps(r, ensure_ascii=False))
                         for r in s["rows"]])
    for r in rules.library()[1]:
        b = r.basis
        con.execute("INSERT INTO rule VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (r.id, RULE_LAYER[r.layer], r.kind, r.summary_zh, r.priority, b.source, b.gb, b.iso, b.clause, b.confidence,
                     r.model_dump_json(exclude_none=True)))


def build_db(path: Path = DB, layer_review: Path = REVIEW_DIR / "layer-review.csv") -> Path:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    _handbook(con)
    _reviews(con, layer_review)
    _curated(con)
    con.commit()
    con.close()
    tmp.replace(path)
    return path


def connect(path: Path = DB) -> sqlite3.Connection:
    if not path.exists():
        build_db(path)
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)


def _squeeze(text: str) -> str:
    """The handbook spaces out characters ("名  称", "内 六 角"); search ignores all whitespace."""
    return re.sub(r"\s+", "", text)


def search(con: sqlite3.Connection, text: str, limit: int = 20) -> list[dict[str, Any]]:
    """Handbook tables whose title, column labels or text contain `text`, title matches first."""
    text = _squeeze(text)
    head = "SELECT t.id, t.layer, t.title, t.volume, t.pages FROM search s JOIN source_table t ON t.id = s.table_id"
    if len(text) >= 3:
        rows = con.execute(head + " WHERE search MATCH ? ORDER BY s.title NOT LIKE ?, rank LIMIT ?",
                           (f'"{text}"', f"%{text}%", limit))
    else:
        # The trigram index needs 3 characters; shorter terms such as 齿轮 or 平键 scan the 6000 rows.
        like = f"%{text}%"
        rows = con.execute(head + " WHERE s.title LIKE ? OR s.body LIKE ? ORDER BY s.title NOT LIKE ? LIMIT ?",
                           (like, like, like, limit))
    return [dict(zip(("id", "layer", "title", "volume", "pages"), r)) for r in rows]


def stats(con: sqlite3.Connection) -> list[tuple]:
    """(layer, tables, failed, model-reviewed, verified, aligned rows) per layer."""
    return con.execute("""SELECT t.layer, COUNT(*), SUM(t.extraction = 'failed'), SUM(t.layer_basis = 'layer_review'),
            SUM(t.review_status = 'verified'), (SELECT COUNT(*) FROM raw_row r JOIN source_table u ON u.id = r.table_id
            WHERE u.layer = t.layer AND r.aligned) FROM source_table t GROUP BY t.layer ORDER BY t.layer""").fetchall()


if __name__ == "__main__":
    if (sys.argv[1] if len(sys.argv) > 1 else "stats") == "build":
        print(build_db())
    else:
        con = connect()
        print("layer   tables  failed  reviewed  verified  rows")
        for row in stats(con):
            print("{:<7} {:>6} {:>7} {:>9} {:>9} {:>6}".format(*row))
        for name in ("standard", "dataset", "data_row", "rule"):
            print(name, con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
