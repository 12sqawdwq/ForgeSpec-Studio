"""Database tier of the handbook test suite (eval/handbook-suite.jsonl): every 3D modelling case
names the handbook tables its values come from, and the standards database must find them."""

import json
from pathlib import Path

import pytest

from forgespec_geo import standards_db as S

SUITE = Path(__file__).resolve().parents[2] / "eval" / "handbook-suite.jsonl"
CASES = [json.loads(line) for line in SUITE.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    return S.connect(S.build_db(tmp_path_factory.mktemp("db") / "standards.sqlite"))


def test_suite_shape_covers_every_handbook_part():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))
    assert {c["part"] for c in CASES} == set(range(1, 24))
    for c in CASES:
        assert c["level"] in ("part", "subassembly", "assembly") and c["support"] in ("supported", "partial", "missing")
        assert c["prompt"] and c["db"] and c["expect"], c["id"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_database_finds_the_source_tables(con, case):
    for q in case["db"]:
        hits = {h["id"] for h in S.search(con, q["q"], 500)}
        assert hits, f"{case['id']}: nothing found for {q['q']}"
        if "table" in q:
            assert q["table"] in hits, f"{case['id']}: {q['q']} does not find table {q['table']}"
