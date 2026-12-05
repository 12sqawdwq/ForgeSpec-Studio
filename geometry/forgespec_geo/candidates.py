"""Catalog evidence for the planner; no design selection or parameter mutation."""

import re

from . import library as L
from . import standards as S
from .families import FAMILIES, catalog


def words(text):
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text.casefold()))


def matches(terms, text):
    tokens = words(text)
    return all(t in tokens or (not t.isascii() and t in text) for t in terms)


def lookup(query="", standard=None, designation=None, interfaces=(), limit=10):
    query = query.strip()
    entries = S.table()["standards"]
    if not standard and (S.exact_standard(query) or re.fullmatch(r"(?:GB(?:/T)?|ISO|DIN|JB/T)\s*\d+[.\d-]*", query, re.I)):
        standard, query = query, ""
    if standard and S._norm(query) == S._norm(standard):
        query = ""
    if not designation and query.casefold() not in FAMILIES:
        identifiers = [word for word in query.split() if re.search(r"\d", word)]
        if len(identifiers) == 1:
            designation = identifiers[0]
            query = " ".join(word for word in query.split() if word != designation)
    elif designation and query.casefold() == designation.casefold():
        query = ""
    exact, approximate = [], []
    terms = words(re.sub(r"\bguide[ -]rail\b", "rail", query.replace("直线导轨", "导轨"), flags=re.I))
    if not standard and not designation and (terms or interfaces):
        for family in catalog():
            ports = re.findall(r"\w+", family["interfaces"].casefold()) + family["hole_interfaces"]
            if not all(port.casefold() in ports for port in interfaces):
                continue
            text = " ".join([family["family"], family["title"], family["interfaces"], *(p["label"] for p in family["params"])])
            if not matches(terms, text):
                continue
            bucket = exact if query.casefold() == family["family"].casefold() else approximate
            bucket.append({**family, "source": "families.FAMILIES", "review_status": "registered", "has_generator": True})

    canonical = S.exact_standard(standard) if standard else None
    represented = set()
    for name, entry in entries.items():
        if interfaces or (standard and name != canonical):
            continue
        labels = " ".join([entry["family"], entry["title"], *entry.get("keywords", [])]).casefold()
        if not matches(terms, labels):
            continue
        if not (standard or designation or terms):
            continue
        link = entry.get("library", {}).get("standard")
        header = L.standard(link) if link else None
        for size in S.available_sizes(name):
            if designation and size.casefold() != designation.casefold():
                continue
            pin = S._pin_size(entry, size)
            key = pin[0] if pin else size
            inline = size in entry["sizes"]
            row = L.get(link, key) if not inline else None
            if row:
                represented.add((link, key))
            (exact if standard or designation else approximate).append({
                "standard": name, "designation": size, "family": entry["family"], "row_key": size if inline else key,
                "source": "standards.json" if inline else {"standard": link, **header["source"]},
                "review_status": "curated" if inline else row.get("status", header["status"]),
                "dimensions": S.size_entry(name, size), "has_generator": True,
            })

    if not interfaces and (standard or designation):
        for item in L.catalogue():
            name = item["id"]
            if standard and S._norm(name) != S._norm(standard):
                continue
            records = [L.get(name, designation)] if designation else L.rows(name)
            if not any(records):
                continue
            head = L.standard(name)
            if not matches(terms, " ".join([name, head["title"], head["title_zh"], head["family"] or ""])):
                continue
            for row in records:
                if not row or (name, str(row[head["key"]])) in represented:
                    continue
                exact.append({"standard": name, "row_key": str(row[head["key"]]), "source": head["source"],
                              "review_status": row.get("status", head["status"]), "dimensions": row, "has_generator": False})
    total = len(exact) + len(approximate)
    return {"exact": exact[:limit], "approximate": approximate[:max(0, limit - len(exact))],
            "total": total, "truncated": total > limit}
