"""The standards library: one JSON file per standard under data/library/<layer>/, compiled into
an SQLite database for lookups.

The JSON files are the reviewed source; the database is a build product next to them (ignored by
git) and is rebuilt whenever a JSON file is newer. Layers: L1 standard data, L2 standard-part
rules, L3 custom-part rules, L4 connection patterns, L5 assembly schemes and checks.

    python -m forgespec_geo.library build   # compile now
    python -m forgespec_geo.library stats   # standards and row counts per layer
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).with_name("data") / "library"
DB = Path(os.environ.get("FORGESPEC_LIBRARY_DB", ROOT / "library.sqlite"))
LAYERS = ("L1", "L2", "L3", "L4", "L5")
REQUIRED = ("description", "source_note", "id", "layer", "title", "title_zh", "key", "columns", "source", "status", "issues", "rows")

SCHEMA = """
CREATE TABLE standards (id TEXT PRIMARY KEY, layer TEXT, title TEXT, title_zh TEXT, year INTEGER, iso TEXT,
    family TEXT, key TEXT, status TEXT, columns TEXT, source TEXT, issues TEXT, file TEXT);
CREATE TABLE rows (standard_id TEXT, key TEXT, status TEXT, data TEXT);
CREATE INDEX rows_key ON rows (standard_id, key);
"""


def files() -> list[Path]:
    return sorted(p for layer in LAYERS for p in (ROOT / layer).glob("*.json"))


def load(path: Path) -> dict[str, Any]:
    body = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if k not in body]
    if missing:
        raise ValueError(f"{path.name}: missing {missing}")
    if body["layer"] != path.parent.name:
        raise ValueError(f"{path.name}: layer {body['layer']} but stored under {path.parent.name}")
    return body


def build_db(path: Path = DB) -> Path:
    with TemporaryDirectory(dir=path.parent) as directory:
        tmp = Path(directory) / path.name
        _compile(tmp)
        tmp.replace(path)
    return path


def _compile(tmp: Path) -> None:
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    for f in files():
        s = load(f)
        con.execute(
            "INSERT INTO standards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s["id"], s["layer"], s["title"], s["title_zh"], s.get("year"), s.get("iso"), s.get("family"), s["key"], s["status"],
             json.dumps(s["columns"], ensure_ascii=False), json.dumps(s["source"], ensure_ascii=False),
             json.dumps(s["issues"], ensure_ascii=False), f"{f.parent.name}/{f.name}"),
        )
        con.executemany(
            "INSERT INTO rows VALUES (?,?,?,?)",
            [(s["id"], str(r.get(s["key"])), r.get("status", s["status"]), json.dumps(r, ensure_ascii=False)) for r in s["rows"]],
        )
    con.commit()
    con.close()


def _stale() -> bool:
    return not DB.exists() or any(f.stat().st_mtime > DB.stat().st_mtime for f in files())


@lru_cache(maxsize=1)
def db() -> sqlite3.Connection:
    if _stale():
        build_db()
    return sqlite3.connect(f"file:{DB}?mode=ro", uri=True, check_same_thread=False)


def standard(standard_id: str) -> dict[str, Any] | None:
    r = db().execute("SELECT id, layer, title, title_zh, year, iso, family, key, status, columns, source, issues FROM standards WHERE id = ?", (standard_id,)).fetchone()
    if not r:
        return None
    keys = ("id", "layer", "title", "title_zh", "year", "iso", "family", "key", "status", "columns", "source", "issues")
    out = dict(zip(keys, r))
    for k in ("columns", "source", "issues"):
        out[k] = json.loads(out[k])
    return out


def get(standard_id: str, key: Any) -> dict[str, Any] | None:
    """One row by the standard's key, such as get('GB/T 276', '6206'); None when absent."""
    r = db().execute("SELECT data FROM rows WHERE standard_id = ? AND key = ?", (standard_id, str(key))).fetchone()
    return json.loads(r[0]) if r else None


def rows(standard_id: str) -> list[dict[str, Any]]:
    return [json.loads(r[0]) for r in db().execute("SELECT data FROM rows WHERE standard_id = ? ORDER BY rowid", (standard_id,))]


def catalogue() -> list[dict[str, Any]]:
    """Every standard with its layer, status and row counts, for /library."""
    q = """SELECT s.id, s.layer, s.title_zh, s.iso, s.status, s.file, COUNT(r.key), SUM(r.status = 'unverified')
           FROM standards s LEFT JOIN rows r ON r.standard_id = s.id GROUP BY s.id ORDER BY s.layer, s.id"""
    keys = ("id", "layer", "title_zh", "iso", "status", "file", "rows", "unverified_rows")
    return [dict(zip(keys, r)) for r in db().execute(q)]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    if cmd == "build":
        print(build_db())
    else:
        for s in catalogue():
            print(f"{s['layer']} {s['id']:<14} {s['rows']:>5} rows  {s['unverified_rows'] or 0:>3} unverified  {s['status']:<10} {s['title_zh']}")
