"""Fastener supplement: GB/T 897-900 studs with GB/T 6170 nuts and GB/T 97.1 washers, GB/T 117 taper pins
in locating plates, GB/T 799 anchor bolts with the handbook's installation rules, GB/T 68 / GB/T 70.3
countersunk screws in countersinks and GB/T 71-78 set screws, all from the library tables."""

from forgespec_geo.analysis import analyze
from forgespec_geo.build import build, check

from test_assemblies import custom, design, gaps, std


def params(r, pid):
    return {p["name"]: p["value"] for p in next(x for x in r["design"]["parts"] if x["id"] == pid)["params"]}


def checks(d):
    out = build(d)
    assert out["ok"], out
    return {c["id"]: c for c in check(out["jobId"])}


def stud_joint(material="铸铁 HT200", **stud):
    block = {**custom("block", "block", length_mm=120, width_mm=80, height_mm=40, hole_pattern="corners", hole_size="M10",
                      hole_type="tapped", edge_distance_mm=15), "material": material}
    cover = custom("cover", "plate", length_mm=120, width_mm=80, thickness_mm=20, hole_pattern="corners", hole_size="M10", edge_distance_mm=15)
    return design([block, cover, custom("stud", "stud_joint", thread_size="M10", **stud)],
                  [("block", "block", 1), ("cover", "cover", 1), ("stud", "stud", 4)],
                  [("cover", "bottom", "block", "top", "coincident", {}), ("stud", "axis", "block", "holes", "coaxial", {})])


def test_stud_into_cast_iron_takes_gb_t_898_and_checks_engagement():
    d = stud_joint(screw_in_material="cast_iron", clamp_thickness_mm=20)
    p = params(analyze(d), "stud")
    # table 6-1-105 M10: bm 12 (GB/T 898), l 35 -> b 16; GB/T 6170 M10 m 8.4; GB/T 97.1 M10 h 2
    assert [p[k] for k in ("standard", "screw_in_length_mm", "length_mm", "thread_length_mm")] == ["GB/T 898", 12, 35, 16]
    c = checks(d)
    assert c["m1:engagement_length"]["status"] == "pass" and "bm 12 >= 1.25d" in c["m1:engagement_length"]["message"]
    assert c["assembly:interference"]["status"] == "pass", c["assembly:interference"]["message"]


def test_stud_standard_and_length_off_the_table_conflict():
    assert "stud:standard:conflict" in gaps(analyze(stud_joint(screw_in_material="cast_iron", standard="GB/T 897", length_mm=50)))
    assert "stud:length_mm:conflict" in gaps(analyze(stud_joint(length_mm=51)))
    assert "stud:length_mm:conflict" in gaps(analyze(stud_joint(clamp_thickness_mm=20, length_mm=30)))  # 30 < 20 + 2 + 8.4 + 3
    # a GB/T 897 stud (bm = d) mated into cast iron fails the engagement check
    c = checks(stud_joint(material="cast iron", standard="GB/T 897", clamp_thickness_mm=20))
    assert c["m1:engagement_length"]["status"] == "fail" and "1.25d" in c["m1:engagement_length"]["message"]


def pinned_plates(pin="8x40", pin_d=8, upper_pin_d=8):
    plate = lambda pid, **kw: custom(pid, "plate", length_mm=120, width_mm=80, thickness_mm=20, hole_pattern="corners", hole_size="M8",
                                     edge_distance_mm=12, **kw)  # noqa: E731 - local factory
    upper = plate("upper", pin_diameter_mm=upper_pin_d) if upper_pin_d else plate("upper")
    return design([plate("lower", hole_type="tapped", pin_diameter_mm=pin_d), upper, std("pin", "GB/T 117", pin), std("screw", "ISO 4762", "M8")],
                  [("lower", "lower", 1), ("upper", "upper", 1), ("pin", "pin", 2), ("screw", "screw", 4)],
                  [("upper", "bottom", "lower", "top", "coincident", {}), ("pin", "axis", "lower", "pin_holes", "coaxial", {}),
                   ("screw", "head_seat", "upper", "holes", "fastened", {}), ("screw", "thread", "lower", "holes", "fastened", {})])


def test_taper_pins_locate_two_plates_on_coaxial_holes():
    d = pinned_plates()
    p = params(analyze(d), "pin")
    assert (p["diameter_mm"], p["length_mm"], p["end_radius_mm"]) == (8, 40, 1)  # table 6-3-3: d 8, a 1, l 22..120
    c = checks(d)
    pins = [v for k, v in c.items() if k.endswith(":pin_holes_coaxial")]
    assert len(pins) == 2 and all(v["status"] == "pass" for v in pins), pins
    assert c["assembly:interference"]["status"] == "pass", c["assembly:interference"]["message"]
    assert "pin:size:conflict" in gaps(analyze(pinned_plates(pin="8x41")))
    # without pin holes in the upper plate each pin locates one part only
    off = checks(pinned_plates(upper_pin_d=None))
    assert all(v["status"] == "fail" for k, v in off.items() if k.endswith(":pin_holes_coaxial"))
    assert "lower:pin_diameter_mm:conflict" in gaps(analyze(pinned_plates(pin_d=7)))


def anchored_base(**anchor):
    base = custom("base", "plate", length_mm=600, width_mm=400, thickness_mm=25, hole_pattern="corners", hole_size="M20", edge_distance_mm=50,
                  clearance_diameter_mm=28)  # table 1-12-4: M20 -> base hole D 28
    return design([base, custom("anchor", "anchor_bolt", thread_size="M20", base_thickness_mm=25, **anchor)],
                  [("base", "base", 1), ("anchor", "anchor", 4)], [("anchor", "axis", "base", "holes", "coaxial", {})])


def test_anchor_bolt_exposed_length_and_embedment_from_the_handbook():
    d = anchored_base()
    p = params(analyze(d), "anchor")
    # table 1-12-5: L3 = 2d = 40; table 1-12-8 hooked M20 >= 200 -> l >= 40 + 25 + 200 -> GB/T 799 300
    assert (p["exposed_length_mm"], p["length_mm"], p["embedment_mm"], p["base_hole_mm"]) == (40, 300, 235, 28)
    c = checks(d)
    assert c["m0:exposed_length"]["status"] == "pass" and "table 1-12-5" in c["m0:exposed_length"]["message"]
    assert "anchor:length_mm:conflict" in gaps(analyze(anchored_base(length_mm=300, grout_mm=50)))  # 300 - 40 - 75 < 200
    assert "a:thread_size:conflict" in gaps(analyze(design([custom("a", "anchor_bolt", thread_size="M18", base_thickness_mm=20)], [("a", "a", 1)], [])))


def test_countersunk_screws_sit_flush_in_countersinks():
    cover = custom("cover", "plate", length_mm=100, width_mm=60, thickness_mm=12, hole_pattern="corners", hole_size="M8",
                   hole_type="countersink", edge_distance_mm=12)
    block = custom("block", "block", length_mm=100, width_mm=60, height_mm=30, hole_pattern="corners", hole_size="M8", hole_type="tapped", edge_distance_mm=12)
    d = design([cover, block, std("screw", "GB/T 70.3", "M8")], [("block", "block", 1), ("cover", "cover", 1), ("screw", "screw", 4)],
               [("cover", "bottom", "block", "top", "coincident", {}), ("screw", "head_seat", "cover", "holes", "fastened", {}),
                ("screw", "thread", "block", "holes", "fastened", {})])
    r = analyze(d)
    # table 6-1-116 GB/T 70.3 M8: dk 17.92, k 4.96; l >= 12 + 8 (steel) -> 20
    assert (params(r, "cover")["countersink_diameter_mm"], params(r, "screw")["length_mm"]) == (17.92, 20)
    c = checks(d)
    assert c["m1:fit"]["status"] == "pass" and "head flush" in c["m1:fit"]["message"]
    assert c["assembly:interference"]["status"] == "pass", c["assembly:interference"]["message"]


def test_set_screw_lengths_come_from_the_table():
    one = lambda designation: analyze(design([std("s", "GB/T 77", designation)], [("s", "s", 1)], []))  # noqa: E731 - local factory
    assert params(one("M6x10"), "s")["point_diameter_mm"] == 4  # table 6-1-118 M6 dp 4
    assert "s:length_mm:conflict" in gaps(one("M6x35"))  # GB/T 77 M6: 4..30
