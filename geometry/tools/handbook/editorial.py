"""One explicit DeepSeek request to edit the review brief; never modifies source values."""
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/handbook-review"


def main():
    receipt = OUT / "editorial-call.json"
    if receipt.exists():
        raise SystemExit("A request was already attempted; inspect the receipt instead of retrying.")
    prompt = """Write an English Markdown review brief for a mechanical CAD standards preparation project.
Use the supplied statistics as evidence. L1 dimensions/tolerances/materials; L2 standard-part selection;
L3 custom-part manufacturability; L4 connections/transmissions; L5 assembly schemes/checks.
The input is extracted candidate data, not verified standards. Automated classification is provisional.
There are 6046 detected numbered tables, 4003 assigned L1-L5. Other/vendor assignments may hide standards
and must be reviewed before claiming whole-book coverage. Charts, figures and prose rules were not
systematically extracted. Six curated JSON datasets exist but automated checks do not establish current
standard validity. Page-based historical coverage incorrectly counted eight tables; do not repeat it.
Create: scope, five-layer responsibility table, exact statistics table, quality issues, ordered work
packages with acceptance criteria, and a pre-integration checklist. Use links to tables.csv, issues.csv,
standard-references.csv and summary.json. A shared standard citation is not a validated dependency.
Every record ultimately needs version/source, units, applicability, input/output, rule conditions,
exceptions, severity, evidence and review status as applicable. Do not invent values or standard clauses.
Do not choose JSON versus database; storage and runtime integration are deferred. Do not claim ready
for production or engineering review complete. State this single call edits summaries only, not all
source rows. Keep the document under 1800 words. No code fences around the document.
"""
    body = {"model": "deepseek-flash", "thinking": {"type": "disabled"},
            "max_tokens": 4500, "messages": [{"role": "system", "content": prompt},
            {"role": "user", "content": (OUT / "summary.json").read_text()}]}
    receipt.write_text(json.dumps({"state": "attempted", "model": body["model"],
                                   "thinking": "disabled", "max_tokens": 4500}, indent=2))
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json",
        "Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
    with urllib.request.urlopen(req, timeout=240) as response:
        result = json.load(response)
    choice = result["choices"][0]
    (OUT / "README.md").write_text(choice["message"]["content"] + "\n")
    receipt.write_text(json.dumps({"state": "completed", "model": result.get("model"),
        "thinking": "disabled", "finish_reason": choice.get("finish_reason"),
        "usage": result.get("usage"), "scope": "summary editing only; source data unchanged"}, indent=2))
    print(receipt.read_text())


if __name__ == "__main__":
    main()
