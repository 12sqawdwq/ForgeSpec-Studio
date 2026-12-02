"""Database tier of the handbook test suite (eval/handbook-suite.jsonl): every 3D modelling case
names the handbook tables its values come from, and the standards database must find them."""

import json
from pathlib import Path

import pytest

from forgespec_geo import standards_db as S
from forgespec_geo import belts, library, seals
from forgespec_geo.families import FAMILIES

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


def test_reviewed_support_matches_exact_case_dimensions():
    status = {c["id"]: c["support"] for c in CASES}
    assert {"o_ring_piston", "v_belt", "v_belt_pulley", "bearing_pair"} <= FAMILIES.keys()
    ring = seals.gland("o_ring_piston", dict(bore_diameter_mm=80, o_ring_section_mm=3.55, service="static"))["ring"]
    assert status["P11-oring-groove"] == ("supported" if ring and ring["d1"] == 75 else "partial")
    belt = belts.drive_design("A", 100, 250, 500)
    assert status["P14-v-belt-drive"] == ("supported" if abs(belt["a_std"] - 500) <= 0.5 else "partial")
    pair = library.get("GB/T 297", "30208")
    assert (pair["d"], pair["D"]) == (40, 80) and status["P08-taper-roller-pair"] == "supported"
