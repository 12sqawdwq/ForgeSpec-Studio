import json
import os
import subprocess
from pathlib import Path

import pytest
from tools.p17_controls import export
from tools.p17_measure import measure


@pytest.mark.parametrize(
    ("control", "contradictions"),
    [
        ("positive", set()),
        ("trapped", {"chain-stop", "input-float-travel"}),
        ("displaced", {"face-overlap"}),
        ("missing", set()),
    ],
)
def test_cold_spur_review(tmp_path, control, contradictions):
    manifest = Path(__file__).parent / "fixtures/p17_spur_acceptance.json"
    gate = os.environ.get(
        "FORGESPEC_ACCEPTANCE_GATE", manifest.parents[3] / "harness/eval/acceptance.mjs"
    )
    if control == "missing":
        packet = {"caseId": "P17-one-stage-reducer", "evidence": []}
    else:
        step = tmp_path / "assembled.step"
        export(control, step)
        packet = measure(step)
    evidence = tmp_path / "evidence.json"
    evidence.write_text(json.dumps(packet))
    result = subprocess.run(
        ["node", gate, manifest, evidence], capture_output=True, text=True, check=False
    )
    report = json.loads(result.stdout)
    assert result.returncode == 1 and report["engineeringPass"] is False
    assert report["coverage"] == {
        "required": 19,
        "tested": 0 if control == "missing" else 13,
    }
    assert {
        r["id"] for r in report["results"] if r["status"] == "contradicted"
    } == contradictions
