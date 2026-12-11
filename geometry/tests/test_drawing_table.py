import json
from pathlib import Path

import pytest

from forgespec_geo.drawing_table import DrawingTableError, _canonical, load_confirmed

FIXTURE = Path(__file__).parent / "fixtures" / "drawing_table_synthetic.json"


def test_confirmed_synthetic_table_loads_with_the_harness_digest():
    t = load_confirmed(FIXTURE)
    assert [g["id"] for g in t["gaps"]] == ["drawing:SYN-103", "sheet:SYN-100"]
    assert t["fits"][0]["kind"] == "clearance"


@pytest.mark.parametrize("edit", ["draft", "tolerance", "float"])
def test_drafts_and_edited_tables_are_refused_but_equal_numbers_are_not(tmp_path, edit):
    t = json.loads(FIXTURE.read_text(encoding="utf-8"))
    row = next(r for r in t["rows"] if r["id"] == "SYN-102:outer_diameter:20")
    if edit == "draft":
        t["status"] = "draft"
    elif edit == "tolerance":
        row["tolerance"]["lower"] = -0.03
    else:
        row["nominal"] = 20.0  # the same value written as a float keeps the digest
    path = tmp_path / "t.json"
    path.write_text(json.dumps(t), encoding="utf-8")
    if edit == "float":
        assert load_confirmed(path)["status"] == "confirmed"
    else:
        with pytest.raises(DrawingTableError):
            load_confirmed(path)


def test_numbers_format_like_javascript_json():
    # Expected strings are JSON.stringify output in Node.
    values = [0.00005, 46.0, 0.1, 1e-06, -0.012, 123456.789, 0.0015]
    assert _canonical(values) == "[0.00005,46,0.1,0.000001,-0.012,123456.789,0.0015]"
