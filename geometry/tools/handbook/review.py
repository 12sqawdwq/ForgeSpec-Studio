"""Build a storage-neutral review inventory from the saved handbook tables."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "geometry/forgespec_geo/data/handbook"
OUT = ROOT / "docs/handbook-review"


def main():
    OUT.mkdir(exist_ok=True)
    records, issues = [], []
    references = defaultdict(list)
    for path in sorted(DATA.glob("*/*.json")):
        if path.parent.name == "ocr":  # raw page transcriptions, not inventory tables
            continue
        b = json.loads(path.read_text())
        blocks = [t for s in b["segments"] for t in s.get("tables", [])]
        normalized = [t.get("normalized", {}) for t in blocks]
        flags = []
        if not blocks:
            flags.append("text_only_requires_layout_review")
        if any(not s.get("tables") and not s.get("text") for s in b["segments"]):
            flags.append("empty_segment")
        if any(not n.get("rows") for n in normalized):
            flags.append("no_normalized_rows")
        if any(any(not c for c in n.get("columns", [])) for n in normalized):
            flags.append("unnamed_columns")
        if any(n.get("unaligned") for n in normalized):
            flags.append("unaligned_cells")
        if b.get("note"):
            flags.append("extraction_note")
        row = dict(layer=b["layer"], table=b["table"], title=b["title"],
                   volume=b["source"]["volume"], pdf_pages=",".join(map(str, b["source"]["pages"])),
                   standards="; ".join(b["standards"]),
                   normalized_rows=sum(len(n.get("rows", [])) for n in normalized),
                   unaligned_rows=sum(len(n.get("unaligned", [])) for n in normalized),
                   status="pending_source_review", issues="; ".join(flags),
                   source_file=str(path.relative_to(ROOT)))
        records.append(row)
        for flag in flags:
            issues.append(dict(layer=b["layer"], table=b["table"], issue=flag, source_file=row["source_file"]))
        for standard in b["standards"]:
            references[standard].append((b["layer"], b["table"]))
    def write(name, rows, fields):
        with (OUT / name).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    write("tables.csv", records, list(records[0]))
    write("issues.csv", issues, ["layer", "table", "issue", "source_file"])
    refs = [dict(standard=s, layers=",".join(sorted({l for l, _ in ts})), tables=",".join(t for _, t in ts)) for s, ts in sorted(references.items())]
    write("standard-references.csv", refs, ["standard", "layers", "tables"])
    with (ROOT / "geometry/tools/handbook/inventory.csv").open() as f:
        inventory = list(csv.DictReader(f))
    pending = [r for r in inventory if r["layer"] not in {"L1", "L2", "L3", "L4", "L5"}]
    for r in pending:
        # Candidates that look like standard data must be reassigned before coverage is claimed.
        r["triage"] = "priority" if (r["standards"] or r["standard_based"] == "True"
                                     or r["proposed_layer"].startswith("L")) else "routine"
    write("unassigned.csv", pending, list(pending[0]))
    failed = [r for r in inventory if r.get("raw", "").startswith("error")]
    for r in failed:
        issues.append(dict(layer=r["layer"], table=r["table"], issue="extraction_failed", source_file=""))
    write("issues.csv", issues, ["layer", "table", "issue", "source_file"])
    expected = {(r["layer"], r["table"]) for r in inventory if r not in failed}
    actual = {(r["layer"], r["table"]) for r in records}
    if expected != actual:
        raise ValueError(f"Inventory mismatch: missing={expected - actual}, unexpected={actual - expected}")
    summary = {layer: dict(tables=sum(r["layer"] == layer for r in records),
                          normalized_rows=sum(r["normalized_rows"] for r in records if r["layer"] == layer),
                          issues=dict(Counter(i["issue"] for i in issues if i["layer"] == layer)))
               for layer in ("L1", "L2", "L3", "L4", "L5", "vendor", "other")}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
