"""Hub unit from a confirmed drawing table, checked against the drawings from its exported STEP."""

import json
from pathlib import Path

import pytest
from build123d import import_step

from forgespec_geo import drawing_check
from forgespec_geo.hub_unit import Table, build

FIXTURES = Path(__file__).parent / "fixtures"
TABLE, BINDING = FIXTURES / "hub_unit_table.json", FIXTURES / "hub_unit_binding.json"


def run(out: Path, overrides=None):
    build(Table.load(TABLE, BINDING, overrides), out)
    return drawing_check.check(Table.load(TABLE, BINDING), out / "model.step")


@pytest.fixture(scope="module")
def nominal(tmp_path_factory):
    out = tmp_path_factory.mktemp("hub")
    return out, run(out)


def by_id(report):
    return {r["id"]: r for r in report["rows"]}


def test_model_matches_every_drawing_row(nominal):
    out, report = nominal
    rows = by_id(report)
    assert report["ok"], [r for r in report["rows"] if r["status"] == "fail"]
    # Every row bound to a role was measured from the STEP, not skipped.
    assert all(r["status"] in ("pass", "info") for r in report["rows"] if r["role"])
    assert rows["SYN-303:spline_teeth:24"]["model"] == 24
    assert rows["SYN-303:pressure_angle:30"]["model"] == pytest.approx(30, abs=0.05)
    assert rows["SYN-301:angle:40"]["model"] == pytest.approx(40, abs=1e-6)
    assert rows["SYN-301:thread:10"]["model"] == "P=1.2500 mm"
    assert rows["SYN-304:thread:12"]["model"] == "P=1.5000 mm"
    assert rows["SYN-304:thread:12"]["status"] == rows["SYN-301:thread:10"]["status"] == "info"
    assert "assumed bolt.knurl_module" in rows["SYN-304:thread:12"]["note"]
    assert rows["bom:GB/T 308.1"]["model"] == 26
    fit = rows["fit:SYN-302:bore_diameter:42~SYN-303:outer_diameter:42"]
    assert fit["status"] == "pass" and fit["model"] == pytest.approx(-0.036, abs=1e-6)
    assert rows["derived:interference"]["status"] == "pass"
    assert 0 <= rows["SYN-300:other:0"]["model"] <= 0.01


def test_optional_stud_features_from_step(tmp_path):
    from build123d import export_step
    from forgespec_geo.hub_unit import bolt

    table = Table.load(TABLE, BINDING)
    table.rows["bolt.thread"]["thread"]["pitch"] = 1.25
    for key, value in [("knurl_module", 0.4), ("knurl_span", 7), ("tip_d", 9), ("tip_angle", 120)]:
        table.rows[f"bolt.{key}"] = {"nominal": value, "tolerance": None}
    path = tmp_path / "stud.step"
    export_step(bolt(table), path)
    stud = import_step(path)
    assert stud.is_valid and len(stud.solids()) == 1
    m = {}
    drawing_check.measure_bolts(table, [drawing_check.Part("bolt", stud.wrapped)], m)
    assert m["_bolt.pitch"] == pytest.approx(1.25, abs=0.002)
    assert m["bolt.knurl_module"] == pytest.approx(0.4)
    assert m["bolt.knurl_span"] == pytest.approx(7)
    assert m["bolt.tip_d"] == pytest.approx(9)
    assert m["bolt.tip_angle"] == pytest.approx(120)


def test_parts_without_drawings_are_unverified_and_not_checked(nominal):
    out, report = nominal
    rows = by_id(report)
    for gap in ("drawing:SYN-305", "drawing:SYN-306", "placeholder:SYN-307"):
        assert rows[gap]["status"] == "not_checked"
    spec = json.loads((out / "spec.json").read_text(encoding="utf-8"))
    unverified = {p["key"]: p for p in spec["parts"] if not p["verified"]}
    assert set(unverified) == {"cage", "encoder_seal", "seal"}
    assert all(p["name"].endswith("（未验证）") for p in unverified.values())
    labels = [c.label for c in import_step(str(out / "model.step")).children]
    assert sorted(n for n in labels if n.endswith("_UNVERIFIED")) == [
        "cage_inboard_UNVERIFIED", "cage_outboard_UNVERIFIED", "encoder_seal_UNVERIFIED", "seal_outboard_UNVERIFIED"]


def test_wrong_dimension_fails_the_check(tmp_path):
    # The outer raceways 0.06 mm too far apart: the spacing row fails and so does the axial play it opens.
    rows = by_id(run(tmp_path, {"outer.groove_spacing": 20.75}))
    assert rows["SYN-301:raceway_position:20.69"]["status"] == "fail"
    assert rows["SYN-301:raceway_position:20.69"]["model"] == pytest.approx(20.75, abs=1e-6)
    assert rows["SYN-300:other:0"]["status"] == "fail"
    assert rows["SYN-303:outer_diameter:140"]["status"] == "pass"


def fingerprint(step: Path):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    out = []
    for c in import_step(str(step)).children:
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(c.wrapped, props)
        g = props.CentreOfMass()
        out.append((c.label, round(props.Mass(), 6), round(g.X(), 6), round(g.Y(), 6), round(g.Z(), 6), len(c.faces())))
    return sorted(out)


def test_same_table_gives_same_geometry(nominal, tmp_path):
    out, _ = nominal
    first = fingerprint(out / "model.step")
    for i in range(2):
        build(Table.load(TABLE, BINDING), tmp_path / str(i))
        assert fingerprint(tmp_path / str(i) / "model.step") == first


def test_live_previews_do_not_change_export_or_checks(nominal, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from forgespec_geo.server import app

    monkeypatch.setenv("FORGESPEC_HUB_BINDING", str(BINDING))
    monkeypatch.setattr("forgespec_geo.build.DATA_DIR", tmp_path)
    response = TestClient(app).post("/hub/build", json=json.loads(TABLE.read_text(encoding="utf-8")))
    response.raise_for_status()
    *events, result = [json.loads(line) for line in response.iter_lines()]
    assert [event["stage"] for event in events] == ["layout", "flange", "rolling", "rings", "step", "readback"]
    assert events[-1]["preview"] == result["jobId"]
    jobs = tmp_path / "jobs"
    assert not list(jobs.glob("preview-*"))
    out, report = nominal
    assert result["summary"] == report["summary"]
    assert fingerprint(jobs / result["jobId"] / "model.step") == fingerprint(out / "model.step")


def test_draft_table_is_refused_unless_marked_provisional(tmp_path):
    from forgespec_geo.drawing_table import DrawingTableError

    draft = json.loads(TABLE.read_text(encoding="utf-8")) | {"status": "draft"}
    draft["clarifications"] = [{"id": "unreadable:SYN-303:outer_diameter:140", "kind": "unreadable",
                                "rows": ["SYN-303:outer_diameter:140"], "message": "sign unclear"}]
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DrawingTableError):
        Table.load(path, BINDING)
    t = Table.load(path, BINDING, draft=True)
    assert t.provisional and t.open == {"SYN-303:outer_diameter:140": "unreadable:SYN-303:outer_diameter:140"}


def test_model_value_must_lie_in_the_tolerance_zone():
    from forgespec_geo.hub_unit import TableError

    table = json.loads(TABLE.read_text(encoding="utf-8"))
    binding = json.loads(BINDING.read_text(encoding="utf-8"))
    reason = {"reason": "selective assembly"}
    t = Table(table, binding | {"modelValues": {"outer.groove_r": {"value": 6.735, **reason}}})
    assert t("outer.groove_r") == 6.735 and t("outer.groove_d") == pytest.approx(76.6)
    with pytest.raises(TableError):
        Table(table, binding | {"modelValues": {"outer.groove_r": {"value": 6.72, **reason}}})
