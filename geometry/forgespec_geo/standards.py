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

DATA = Path(__file__).with_name("data") / "standards.json"

PARAM_LABELS = {
    "size": "规格",
    "d": "公称直径",
    "pitch": "螺距",
    "head_diameter": "头部直径",
    "head_height": "头部高度",
    "socket_size": "内六角对边",
    "width_across_flats": "对边宽度",
    "length_mm": "公称长度",
    "thickness": "厚度",
    "inner_diameter": "内径",
    "outer_diameter": "外径",
    "diameter": "直径",
    "length": "长度",
    "width": "宽度",
    "height": "高度",
}

SCREW_STANDARDS = ("ISO 4762", "ISO 4017")


@lru_cache(maxsize=1)
def table() -> dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"[\s_]+", "", text).upper()


def resolve_standard(name: str) -> str | None:
    """Map 'ISO4762', 'GB/T 70.1', 'din 912' ... to the canonical key."""
    wanted = _norm(name)
    for key, entry in table()["standards"].items():
        if _norm(key) == wanted or any(_norm(alias) == wanted for alias in entry.get("aliases", [])):
            return key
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


def size_entry(standard: str, size: str) -> dict[str, Any] | None:
    entry = table()["standards"].get(standard)
    if not entry:
        return None
    sizes = entry["sizes"]
    return sizes.get(size) or sizes.get(size.lower()) or sizes.get(size.upper())


def available_sizes(standard: str) -> list[str]:
    entry = table()["standards"].get(standard)
    return list(entry["sizes"]) if entry else []


def nearest_sizes(standard: str, size: str, n: int = 3) -> list[str]:
    sizes = available_sizes(standard)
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
    wanted = resolve_standard(standard) if standard else None
    for key, entry in table()["standards"].items():
        if wanted and key != wanted:
            continue
        hay = " ".join([key, entry["title"], entry["family"], *entry.get("aliases", []), *entry.get("keywords", [])]).lower()
        score = 10 if wanted else sum(3 for t in tokens if t in hay) + sum(2 for kw in entry.get("keywords", []) if kw in query)
        if not score and tokens:
            continue
        sizes = entry["sizes"]
        shown = {s: v for s, v in sizes.items() if not size_tokens or s.upper() in size_tokens} or sizes
        results.append(
            {
                "standard": key,
                "title": entry["title"],
                "family": entry["family"],
                "aliases": entry.get("aliases", []),
                "default_attributes": entry.get("default_attributes", {}),
                "grades": entry.get("grades", []),
                "sizes": shown,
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


def counterbore(size: str) -> tuple[float, float] | None:
    """DIN 974-1 counterbore diameter for ISO 4762 heads, depth = k + clearance."""
    rule = table()["rules"]["counterbore_socket_head"]
    dia = rule["table"].get(size)
    head = size_entry("ISO 4762", size)
    if dia is None or head is None:
        return None
    return float(dia), float(head["head_height"]) + float(rule["depth_clearance_mm"])


def thread(size: str) -> dict[str, float] | None:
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
