"""Standards tables and the deterministic rules derived from them.

All standard-part dimensions come from data/standards.json. Nothing here invents a size:
lookups that miss return None and the caller reports a gap.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import library as L

DATA = Path(__file__).with_name("data") / "standards.json"

PARAM_LABELS = {
    "size": "规格",
    "d": "公称直径",
    "pitch": "螺距",
    "head_diameter": "头部直径",
    "head_height": "头部高度",
    "socket_size": "内六角对边",
    "width_across_flats": "对边宽度",
    "shank_diameter": "光杆直径 ds",
    "length_mm": "公称长度",
    "thickness": "厚度",
    "inner_diameter": "内径",
    "cross_section": "截面直径",
    "outer_diameter": "外径",
    "diameter": "直径",
    "length": "长度",
    "width": "宽度",
    "height": "高度",
}

SCREW_STANDARDS = ("ISO 4762", "ISO 4017", "GB/T 27")
COUNTERSUNK_STANDARDS = ("GB/T 68", "GB/T 70.3")  # 90 degree heads that sink flush into a countersink
SEARCH_SIZES = 24  # sizes shown per standard when the query names none; size_count gives the total


@lru_cache(maxsize=1)
def table() -> dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"[\s_]+", "", text).upper()


def exact_standard(name: str) -> str | None:
    """Map 'ISO4762', 'GB/T 70.1', 'din 912' ... to the canonical key."""
    wanted = _norm(name)
    for key, entry in table()["standards"].items():
        if _norm(key) == wanted or any(_norm(alias) == wanted for alias in entry.get("aliases", [])):
            return key
    return None


def resolve_standard(name: str) -> str | None:
    if key := exact_standard(name):
        return key
    wanted = _norm(name)
    for key, entry in table()["standards"].items():
        names = [key, *entry.get("aliases", [])]
        if any(_norm(n) in wanted for n in names):
            return key
    return None


def parse_designation(designation: str) -> tuple[str, float | None]:
    """'M6x20' -> ('M6', 20.0); 'M6' -> ('M6', None); '6001' -> ('6001', None)."""
    text = designation.strip().upper().replace("×", "X").replace("*", "X").replace(" ", "")
    match = re.fullmatch(r"(M\d+(?:\.\d+)?)(?:-\d+(?:\.\d+)?)?(?:[X-](\d+(?:\.\d+)?))?", text)
    if match:
        length = float(match.group(2)) if match.group(2) else None
        return match.group(1), length
    return text.lower() if "X" in text else text, None


def _pin_size(entry: dict[str, Any], size: str) -> tuple[str, float] | None:
    """'8x40' of a pin standard in the library: (row key '8', length 40)."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", size.upper()) if entry.get("kind") == "pin" else None
    return (f"{float(m.group(1)):g}", float(m.group(2))) if m else None


def _library_size(entry: dict[str, Any], size: str) -> dict[str, Any] | None:
    """A size from the standards library table the entry points to, renamed to the entry's fields. A pin
    size names its length too ('8x40'), which must be one of the row's lengths."""
    link = entry.get("library")
    pin = _pin_size(entry, size)
    row = L.get(link["standard"], pin[0] if pin else size) if link else None
    if not row or row.get("status") == "unverified" or (pin and pin[1] not in row.get("lengths", [])):
        return None
    out = {name: row[col] for name, col in link["fields"].items() if row.get(col) is not None}
    return {**out, "length": pin[1]} if pin else out


def size_entry(standard: str, size: str) -> dict[str, Any] | None:
    entry = table()["standards"].get(standard)
    if not entry:
        return None
    sizes = entry["sizes"]
    return sizes.get(size) or sizes.get(size.lower()) or sizes.get(size.upper()) or _library_size(entry, size)


def available_sizes(standard: str) -> list[str]:
    entry = table()["standards"].get(standard)
    if not entry:
        return []
    link = entry.get("library")
    rows = [r for r in L.rows(link["standard"]) if r.get("status") != "unverified"] if link else []
    key = L.standard(link["standard"])["key"] if link else None
    extra = [f"{r[key]}x{l:g}" for r in rows for l in r["lengths"]] if entry.get("kind") == "pin" else [r[key] for r in rows]
    return list(dict.fromkeys([*entry["sizes"], *extra]))


def nearest_sizes(standard: str, size: str, n: int = 3) -> list[str]:
    sizes = available_sizes(standard)
    pin = _pin_size(table()["standards"].get(standard) or {}, size)
    if pin:
        d, length = float(pin[0]), pin[1]
        return sorted(sizes, key=lambda s: (abs(float(s.split("x")[0]) - d), abs(float(s.split("x")[1]) - length)))[:n]
    m = re.match(r"M(\d+(?:\.\d+)?)", size.upper())
    if not m:
        return sizes[:n]
    target = float(m.group(1))
    metric = [s for s in sizes if s.startswith("M")]
    return sorted(metric, key=lambda s: abs(float(s[1:]) - target))[:n]


def search(query: str = "", standard: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """Keyword search over the standards table for the lookup_standard tool."""
    results = []
    tokens = [t for t in re.findall(r"[A-Za-z0-9.]+|[\u4e00-\u9fff]+", query.lower()) if t]
    size_tokens = {t.upper() for t in tokens if re.fullmatch(r"m\d+", t)}
    wanted = exact_standard(standard) if standard else None
    if standard and not wanted:
        return []
    for key, entry in table()["standards"].items():
        if wanted and key != wanted:
            continue
        hay = " ".join([key, entry["title"], entry["family"], *entry.get("aliases", []), *entry.get("keywords", [])]).lower()
        score = 10 if wanted else sum(3 for t in tokens if t in hay) + sum(2 for kw in entry.get("keywords", []) if kw in query)
        if not score and tokens:
            continue
        names = available_sizes(key)
        picked = [s for s in names if s.upper() in size_tokens or s in tokens] or names[:SEARCH_SIZES]
        shown = {s: size_entry(key, s) for s in picked}
        results.append(
            {
                "standard": key,
                "title": entry["title"],
                "family": entry["family"],
                "aliases": entry.get("aliases", []),
                "default_attributes": entry.get("default_attributes", {}),
                "grades": entry.get("grades", []),
                "sizes": shown,
                "size_count": len(names),
                "score": score,
            }
        )
    results.sort(key=lambda r: -r["score"])
    for r in results:
        r.pop("score")
    return results[:limit]


def clearance_hole(size: str, series: str = "medium") -> float | None:
    row = table()["rules"]["iso273_clearance"]["table"].get(size)
    return row.get(series) if row else None


def reamed_hole(size: str) -> float | None:
    """Reamed hole diameter for a GB/T 27 bolt: its shank ds (h9), the hole reamed to the same nominal size."""
    row = size_entry("GB/T 27", size)
    return float(row["shank_diameter"]) if row else None


def counterbore(size: str) -> tuple[float, float] | None:
    """DIN 974-1 counterbore diameter for ISO 4762 heads, depth = k + clearance."""
    rule = table()["rules"]["counterbore_socket_head"]
    dia = rule["table"].get(size)
    head = size_entry("ISO 4762", size)
    if dia is None or head is None:
        return None
    return float(dia), float(head["head_height"]) + float(rule["depth_clearance_mm"])


def countersink(standard: str, size: str) -> tuple[float, float] | None:
    """Countersink for a GB/T 68 / GB/T 70.3 head: diameter at the surface = head dk, depth = head k (90 degrees)."""
    head = size_entry(standard, size) if standard in COUNTERSUNK_STANDARDS else None
    return (float(head["head_diameter"]), float(head["head_height"])) if head else None


def thread(size: str) -> dict[str, float] | None:
    """Coarse thread M<d> from GB/T 196/193 in the library, then the legacy table."""
    row = L.get("GB/T 196", size)
    if row and row["coarse"] and row.get("status") != "unverified":
        return {"d": row["d"], "pitch": row["pitch"]}
    return table()["metric_threads"].get(size)


def engagement_materials() -> dict[str, dict[str, Any]]:
    return table()["rules"]["thread_engagement"]["materials"]


def min_engagement(size: str, material: str) -> float | None:
    t = thread(size)
    mat = engagement_materials().get(material)
    if not t or not mat:
        return None
    return round(t["d"] * mat["factor"], 2)


def pick_length(standard: str, size: str, minimum: float) -> float | None:
    """Smallest preferred length from the table that is >= minimum."""
    entry = size_entry(standard, size)
    if not entry:
        return None
    for length in entry.get("lengths", []):
        if length >= minimum - 1e-6:
            return float(length)
    return None


def round_up(value: float, step: float) -> float:
    return math.ceil(value / step - 1e-9) * step


def fmt(value: float) -> str:
    return f"{value:g}"
