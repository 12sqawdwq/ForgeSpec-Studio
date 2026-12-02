import json

from forgespec_geo.build import DATA_DIR, build, check
from test_assemblies import load


def test_external_pump_rotors_mesh_on_separate_shafts():
    out = build(load("gear_pump_rotors"))
    assert out["ok"] and not out["notes"], out
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["gear_mesh:mesh"]["status"] == checks["assembly:interference"]["status"] == "pass"
    report = json.loads((DATA_DIR / "jobs" / out["jobId"] / "report.json").read_text())
    positions = {n["instanceId"]: n["positionMm"] for n in report["nodes"]}
    assert positions["driving"] == [0, 0, 0] and positions["driven"] == [36, 0, 0]
    assert positions["input"] == [0, 0, -30] and positions["idler"] == [36, 0, -30]
    assert {r["partId"]: r["qty"] for r in report["bom"]} == {"gear": 2, "input": 1, "idler": 1}
