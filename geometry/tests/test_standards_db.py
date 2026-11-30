"""The standards database holds every handbook table, applies layer-review decisions and keeps the
curated datasets and rules queryable."""

import csv

import pytest

from forgespec_geo import standards_db as S


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("db")
    review = tmp / "layer-review.csv"
    with review.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["table", "old_layer", "new_layer", "standard_based", "standards", "confidence", "reason"])
        w.writerow(["8-3-25", "other", "L2", "False", "", "low", "test decision"])
    return S.connect(S.build_db(tmp / "standards.sqlite", review))


def test_every_inventory_table_is_present_once(con):
    with S.INVENTORY.open(encoding="utf-8") as f:
        inventory = {r["table"] for r in csv.DictReader(f)}
    ids = [r[0] for r in con.execute("SELECT id FROM source_table")]
    assert len(ids) == len(set(ids)) and set(ids) == inventory


def test_failed_extractions_are_kept_without_rows(con):
    failed = dict(con.execute("SELECT id, file FROM source_table WHERE extraction = 'failed'").fetchall())
    assert failed and all(v is None for v in failed.values())
    assert not con.execute(
        "SELECT 1 FROM raw_row WHERE table_id IN (SELECT id FROM source_table WHERE extraction = 'failed')").fetchone()


def test_layer_review_overrides_classifier_and_is_logged(con):
    row = con.execute("SELECT layer, layer_basis, layer_confidence FROM source_table WHERE id = '8-3-25'").fetchone()
    assert row == ("L2", "layer_review", "low")
    assert con.execute("SELECT value FROM review WHERE object_id = '8-3-25' AND field = 'layer'").fetchone() == ("L2",)
    assert con.execute("SELECT layer_basis FROM source_table WHERE id = '6-1-180'").fetchone() == ("classifier",)


def test_review_of_unknown_table_fails(tmp_path):
    review = tmp_path / "layer-review.csv"
    review.write_text("table,new_layer,confidence,reason\n99-9-9,L1,high,x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="99-9-9"):
        S.build_db(tmp_path / "db.sqlite", review)


def test_chinese_search_and_citations(con):
    assert "6-1-180" in {r["id"] for r in S.search(con, "轴用弹性挡圈", 50)}
    assert "6-1-6" in {r["id"] for r in S.search(con, "普通螺纹公差带", 50)}
    assert con.execute("SELECT 1 FROM citation WHERE standard_code = 'GB/T 276'").fetchone()


def test_curated_datasets_and_rules_are_loaded(con):
    assert con.execute("SELECT key FROM data_row WHERE dataset_id = 'GB/T 276' AND key = '6206'").fetchone()
    layers = {r[0] for r in con.execute("SELECT layer FROM rule")}
    assert layers and layers <= {"L1", "L2", "L3", "L4", "L5"}
