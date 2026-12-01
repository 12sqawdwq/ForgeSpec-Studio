"""O-ring glands: groove sizes come from GB/T 3452.3, the recommended O-ring from GB/T 3452.1 agrees
with the handbook's piston table 11-5-6, and a seated O-ring passes the seal check while a wrong
section fails it."""

import pytest

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check


def custom(pid, family, **params):
    return {"id": pid, "name": pid, "kind": "custom", "family": family, "material": "steel",
            "params": [{"name": k, "value": v, "source": "user"} for k, v in params.items()]}


def o_ring(pid, designation):
    return {"id": pid, "name": pid, "kind": "standard", "standard": {"standard": "GB/T 3452.1", "designation": designation}, "params": []}


def single(part):
    return {"name": "p", "assembly": {"id": "asm", "name": "p", "instances": [{"id": part["id"], "partId": part["id"], "qty": 1}], "mates": []},
            "parts": [part]}


def seated(gland, ring):
    return {"name": "s", "assembly": {"id": "asm", "name": "s",
                                      "instances": [{"id": "g", "partId": "g", "qty": 1}, {"id": "o", "partId": "o", "qty": 1}],
                                      "mates": [{"id": "m0", "a": {"instanceId": "g", "interface": "groove"},
                                                 "b": {"instanceId": "o", "interface": "axis"}, "type": "coaxial"}]},
            "parts": [gland, ring]}


def params(r):
    return {p["name"]: p["value"] for p in r["design"]["parts"][0]["params"]}


@pytest.mark.parametrize("bore, section, ring", [(43, "3.55", "36.5x3.55"), (73, "3.55", "65x3.55"), (74, "3.55", "67x3.55"),
                                                 (100, "3.55", "92.5x3.55"), (34, "2.65", "29x2.65")])
def test_piston_o_ring_matches_the_handbook_table(bore, section, ring):
    p = params(analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=bore, o_ring_section_mm=section, length_mm=30))))
    assert p["o_ring"] == ring
    assert p["groove_diameter_mm"] == pytest.approx(bore - 2 * {"3.55": 2.85, "2.65": 2.10}[section])  # d3 = d4 - 2t


def test_pneumatic_service_uses_its_own_width_and_depth():
    p = params(analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=50, o_ring_section_mm="5.3", service="pneumatic", length_mm=40))))
    assert (p["groove_width_mm"], p["groove_depth_mm"]) == (6.9, 4.5)


def test_a_section_outside_the_series_is_a_conflict():
    r = analyze(single(custom("p", "o_ring_piston", bore_diameter_mm=50, o_ring_section_mm="3", length_mm=40)))
    assert any(g["param"] == "o_ring_section_mm" and g["required"] for g in r["gaps"])


@pytest.mark.parametrize("gland, ring, ok", [
    (custom("g", "o_ring_piston", bore_diameter_mm=43, o_ring_section_mm="3.55", length_mm=30), "36.5x3.55", True),
    (custom("g", "o_ring_rod_gland", rod_diameter_mm=25, o_ring_section_mm="3.55", length_mm=30), "25x3.55", True),
    (custom("g", "o_ring_piston", bore_diameter_mm=43, o_ring_section_mm="3.55", length_mm=30), "37.5x2.65", False),
])
def test_seated_o_ring_seal_check(gland, ring, ok):
    out = build(seated(gland, o_ring("o", ring)))
    checks = {c["id"]: c for c in check(out["jobId"])}
    assert checks["m0:seal"]["status"] == ("pass" if ok else "fail")
    assert checks["assembly:interference"]["status"] == "pass"  # the squeezed ring is judged by the seal check
