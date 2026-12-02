"""The standards library. Spot values are the published standard values, written down independently
of the extraction, so a misaligned column or a footnote read as a digit fails here."""

import pytest

from forgespec_geo import library as L


def test_every_file_loads_with_unique_keys():
    for f in L.files():
        s = L.load(f)
        keys = [r[s["key"]] for r in s["rows"]]
        assert len(keys) == len(set(keys)), f"{s['id']}: duplicate keys"
        assert s["status"] in ("checked", "unverified")
        assert (s["status"] == "unverified") == bool(s["issues"]), s["id"]


def test_spring_series_matches_page_523():
    assert L.get("Helical spring series", "compression_coils")["values"][20:28] == [9, 9.5, 10, 10.5, 11.5, 12.5, 13.5, 14.5]
    assert L.get("Helical spring series", "extension_coils")["values"][-4:] == [70, 80, 90, 110]
    assert 16 in L.get("Helical spring series", "mean_diameter")["values"]
    assert 16 not in L.get("Helical spring series", "mean_diameter")["secondary"]


@pytest.mark.parametrize(
    "std,key,expected",
    [
        ("GB/T 276", "6206", {"d": 30, "D": 62, "B": 16, "Cr_kN": 19.5}),
        ("Geneva ratios", "4", {"lambda": 0.70711, "zeta": 0.70711}),
        ("Y2 B3", "Y2-132S-4", {"B": 140, "L": 470}),
        ("Y2 B3", "Y2-132M-4", {"A": 216, "B": 178, "H": 132, "K": 12, "D": 38, "E": 80}),
        ("JG rubber isolator", "JG", {"bore": 12.5, "H": 53, "range_max_n": 980}),
        ("QPZ5-3 mounting", "QPZ5-3", {"bore_mm":80,"L":165,"D":540}),
        ("QPBZ12-3 mounting", "QPBZ12-3", {"bore_mm":200,"holes":24,"hole_mm":26}),
        ("QPWZ8-2 mounting", "QPWZ8-2", {"bore_mm":90,"K":648,"setback":32}),
        ("YWZ4 drum brake", "YWZ4-200/E23", {"thruster":"Ed23/5","D":200,"h1":170,"H":436,"K":175}),
        ("Ed thruster pins", "Ed23/5", {"pin_pitch":286,"upper_pin":12,"lower_pin":16}),
        ("Brake wheel 200", "200-Y30", {"B":85,"L":82,"D1":180,"d2":30}),
        ("Rectangular jaw ratios", "rectangular", {"id_max":0.75,"angle_min_deg":1,"root_clearance_mm":0.5}),
        ("Geneva ratios", "9", {"lambda": 0.34202, "zeta": 0.93969}),
        ("Single hook 1.6", "1.6 M M5", {"thread":"M30", "l2":68, "l4":221, "capacity_t":2}),
        ("Cast sheave 12", "125", {"r":6.5,"W":25,"H":20,"B_cast":36}),
        ("Drum series 14", "400", {"P1":16,"r":7.5,"H1_min":5,"r1_min":0.8}),
        ("Trough idler G404", "G404", {"L":315,"d1":25,"b":18,"n":10,"m":4,"C":855,"H2":383}),
        ("GB/T 145", "2.5", {"D1": 5.3, "D2": 8, "l2": 3.2}),
        ("GB/T 158", "14", {"Bmin": 23, "Cmin": 9, "Hmin": 23, "pitches": [50, 63, 80, 100]}),
        ("GB/T 6403.3", "0.3", {"h": 0.198, "P": 0.942}),
        ("JB/T 7273.3", "160", {"d": 16, "b": 5, "t": 18.3, "l": 16, "grip_D": 22}),
        ("Steel sections", "L50x5", {"d": 5, "r": 5.5, "mass": 3.770}),
        ("Steel sections", "[10", {"b": 48, "d": 5.3, "t": 8.5, "r1": 4.2}),
        ("Steel sections", "50x50x3", {"h": 50, "d": 3, "mass": 4.245}),
        ("Grey iron", "HT250", {"class_density_kg_m3": 7250, "separate_bar_min_tensile_mpa": 250}),
        ("GB/T 276", "6005", {"d": 25, "D": 47, "B": 12}),
        ("GB/T 276", "6307", {"d": 35, "D": 80, "B": 21}),
        ("GB/T 276", "623", {"d": 3, "D": 10, "B": 4}),
        ("GB/T 196", "M12", {"pitch": 1.75, "d2": 10.863, "d1": 10.106, "coarse": True}),
        ("GB/T 196", "M20", {"pitch": 2.5, "d2": 18.376, "d1": 17.294}),
        ("GB/T 196", "M33", {"pitch": 3.5}),
        ("GB/T 196", "M12x1.25", {"coarse": False, "d2": 11.188}),
        ("GB/T 1095", "8x7", {"shaft_over_mm": 22, "shaft_to_mm": 30, "t1": 4.0, "t2": 3.3}),
        ("GB/T 1095", "12x8", {"shaft_over_mm": 38, "shaft_to_mm": 44, "t1": 5.0, "t2": 3.3}),
        ("GB/T 1800.1", "30.0", {"IT6_um": 13, "IT7_um": 21, "IT8_um": 33}),
        ("GB/T 1800.1", "120.0", {"IT11_um": 220, "IT12_um": 350}),
        ("GB/T 894.1", "52", {"s": 2.0, "d2": 49.0, "m": 2.2}),
        ("GB/T 1357", "m6.5", {"series": "II", "avoid": True}),
        ("GB/T 292", "7206C", {"d": 30, "D": 62, "B": 16, "a": 14.2}),
        ("GB/T 292", "7206AC", {"d": 30, "D": 62, "B": 16, "a": 18.7}),
        ("GB/T 292", "7008C", {"d": 40, "D": 68, "B": 15}),
        ("GB/T 292", "7310B", {"d": 50, "D": 110, "B": 27, "a": 47.5}),
        ("GB/T 301", "51208", {"d": 40, "D": 68, "T": 19}),
        ("GB/T 301", "51100", {"d": 10, "D": 24, "T": 9}),
        ("GB/T 301", "51310", {"d": 50, "D": 95, "T": 31}),
        ("GB/T 297", "30205", {"d": 25, "D": 52, "T": 16.25, "B": 15, "C": 13}),
        ("GB/T 297", "32210", {"d": 50, "D": 90, "T": 24.75}),
        ("GB/T 283", "NU205E", {"d": 25, "D": 52, "B": 15, "Fw": 31.5, "variant": "NU"}),
        ("GB/T 283", "N205E", {"d": 25, "D": 52, "Ew": 46.5}),
        ("GB/T 288", "22208CC/W33", {"d": 40, "D": 80, "B": 23}),
        ("GB/T 281", "1204", {"d": 20, "D": 47, "B": 14}),
        ("GB/T 3452.1", "50x3.55", {"d1": 50, "d2": 3.55, "d1_tol": 0.48}),
        ("GB/T 3452.3", "3.55", {"b": 4.8, "t_piston_hydraulic": 2.85, "h_axial": 2.75}),
        ("GB/T 13871.1", "40x62x8", {"d1": 40, "D": 62, "b": 8, "lead_in_max": 3.5, "a_min": 8.9, "r_max": 0.5}),
        ("GB/T 13871.1", "105x130x12", {"avoid": True, "lead_in_max": 5.5, "a_min": 13.2, "c_max": 1.5, "r_max": 0.75}),
        ("Felt ring seal", "45", {"D": 61, "d1": 44, "B": 8, "D0": 60, "d0": 46, "b": 7, "delta_steel_min": 12, "delta_cast_iron_min": 15}),
        ("Felt ring seal", "185", {"d1": 182, "status": "unverified"}),  # printed 182, the series gives 183
        ("JB/ZQ 4245", ">80~120", {"R": 2, "t": 6, "b": 5}),
        ("Bearing cap flange", "72", {"D1": 95, "D2": 115, "d4": "M10", "n1": 4}),
        ("JB/T 7940.1", "M10x1", {"H": 18, "h": 10, "h1": 7, "S": 11}),
        ("JB/T 7940.3", "25", {"d": "M14x1.5", "l": 12, "H": 24, "h": 34, "D_A": 41, "D_B": 44}),
        ("JB/T 7941.1", "32", {"D": 43, "d3": 45, "status": "unverified"}),
        ("JB/T 7941.2", "10", {"d0": "M16x1.5", "D": 22, "S": 21, "H": 15, "engagement_min": 8}),
        ("JB/ZQ 4444", "M16x1.5", {"d1": 21, "l": 12, "L": 15, "S": 8, "t_min": 7.5}),
        ("Gearbox drain plug", "G1/2", {"D": 30, "D1": 25.4, "S": 22, "h": 13, "L": 15}),
        ("Helical spring calculation", "2x16", {"rate_per_turn": 38.6, "mandrel_max": 12, "sleeve_min": 20, "initial_tension": 14.7}),
        ("Helical spring calculation", "1.6x12", {"limit_load": 101.33, "deflection_per_turn": 2.706, "rate_per_turn": 37.5}),
        ("Helical spring calculation", "2x14", {"deflection_per_turn": 1.923, "status": "unverified"}),
        ("GB/T 10412", "A", {"bd": 11, "ha_min": 2.75, "hf_min": 8.7, "e": 15, "f_min": 9, "dd_min": 75}),
        ("GB/T 10412", "SPB", {"bd": 14, "hf_min": 14, "e": 19, "dd_min": 140}),
        ("GB/T 1243", "08A", {"p": 12.7, "d1": 7.92, "b1": 7.85, "pt": 14.38, "Q1_kN": 13.8}),
        ("GB/T 1243", "16B", {"p": 25.4, "d1": 15.88, "b1": 17.02, "b4": None}),  # printed b4 86.1 dropped
        ("GB/T 11616", "XL", {"pb": 5.08, "s": 2.57, "ht": 1.27, "two_delta": 0.508}),
        ("GB/T 11616", "5M", {"pb": 5, "ht": 2.06, "pulley_hg": 2.16, "two_delta": 1.144}),
        ("GB/T 11544 lengths", "A-1400", {"KL": 0.96}),
        ("GB/T 11544 lengths", "SPZ-630", {"KL": 0.82}),
        ("V-belt wrap factor", "120", {"Ka": 0.82}),
        ("V-belt ratings", "A-100-1450", {"P1": 1.32}),
        ("V-belt ratings", "SPZ-63-1450", {"P1": 0.93, "P1_i1_5": 1.16, "P1_i3": 1.23}),
        ("GB/T 5272", "LM3-24", {"T_Nm": 100, "D": 70, "L_Y": 52, "L_J1": 38, "L0": 103}),
        ("GB/T 5843", "GY4-30", {"D": 105, "D1": 55, "L_Y": 82, "T_Nm": 224}),
        ("GB/T 4323", "LT5-30", {"D": 130, "s": 5, "L_Y": 82, "T_Nm": 125}),
        ("GB/T 27", "M16", {"ds_max": 17, "s": 24, "k": 9, "e_min": 26.75, "l2": 3}),
        ("GB/T 7810", "UCP 208", {"d": 40, "D": 80, "H": 49.2, "J": 136, "L_max": 186, "N_min": 13}),
        ("GB/T 7810", "UCFU 204", {"A_max": 34, "J": 63.5, "L_max": 88, "A1_max": 15, "A2": 19, "N_min": 10.5}),
        ("GB/T 7813", "SN 507", {"d1": 30, "d": 35, "D": 72, "g": 33, "H": 50, "J": 150, "S": "M12"}),
        ("GB/T 812", "M40x1.5", {"dk": 58, "d1": 49, "m": 10, "h_min": 6, "t_min": 3, "C": 1.5, "C1": 0.5, "bearing_locking": True}),
        ("GB/T 812", "M160x3", {"dk": 210, "d1": 190, "m": 26, "h_min": 16, "t_min": 7, "C": 2, "C1": 1.5, "slots": 6}),
        ("GB/T 858", "40", {"d": 40.5, "D": 62, "D1": 49, "S": 1.5, "b": 5.7, "a": 37, "h": 5, "b1": 6, "t": None}),
        ("JB/T 2560", "HZ050", {"d": 50, "D": 60, "R": 45, "B": 75, "L": 185, "L1": 140, "H": 100, "h": 50, "d1": 24, "oil_cup_thread": "M10x1"}),
        ("JB/ZQ 4613", "50", {"D": 60, "D1": 68, "lengths": [40, 50, 60], "B_oil": 75, "oil_hole_d1": 8}),
        ("JB/ZQ 4613", "36", {"avoid": True, "D": 46, "B_oil": 60}),
        ("JB/T 2300", "011.30.500", {"D": 602, "d": 398, "H": 80, "D1": 566, "D2": 434, "n": 20, "hole_d": 18, "bolt_size": "M16", "D3": 501, "d1": 498, "b": 60, "m": 5, "De": 629, "z": 123}),
        ("JB/T 2300", "013.25.500", {"d1": 499, "m": 5, "De": 367, "z": 74, "T_1e4N": 5.2, "mass_kg": 85}),
        ("JB/T 2300", "131.25.500", {"D": 634, "d": 366, "H": 148, "D3": None, "H1": 138, "b": 80, "De": 664, "z": 130}),
        ("GB/T 12368", "1.125", {"module": 1.125}),
        ("GB/T 12368", "50", {"module": 50}),
        ("GB/T 12369", "GB/T 12369", {"alpha_deg": 20, "ha_star": 1, "c_star": 0.2}),
        ("GB/T 9163", "GE4E", {"d": 4, "D": 12, "B": 5, "C": 3, "dk": 8, "alpha_deg": 16}),
        ("GB/T 858", "64", {"d": 65, "D": 100, "D1": 84, "S": 1.5, "b": 7.7, "a": 61, "h": 6, "b1": 8, "t": 60}),
        ("GB/T 897", "M10", {"bm_897": 10, "bm_898": 12, "bm_899": 15, "bm_900": 20}),
        ("GB/T 897", "M14", {"avoid": True, "bm_898": None, "bm_899": 21}),
        ("GB/T 897", "M48", {"bm_898": 60, "bm_899": 72, "bm_900": 96}),
        ("GB/T 6170", "M20", {"s": 30, "e_min": 33, "dw_min": 27.7, "m": 18}),
        ("GB/T 6170", "M5", {"s": 8, "e_min": 8.8, "dw_min": 6.9, "m": 4.7}),
        ("GB/T 6172.1", "M20", {"m": 10}),
        ("GB/T 97.1", "M20", {"d1": 21, "d2": 37, "h": 3}),
        ("GB/T 117", "8", {"a": 1}),
        ("GB/T 117", "50", {"a": 6.3}),
        ("GB/T 799", "M20", {"b_min": 52, "D": 30, "h": 127, "l1_extra": 110, "lengths": [300, 400, 500, 630]}),
        ("GB/T 799", "M48", {"b_min": 108, "D": 70, "h": 302, "l1_extra": 255}),
        ("Anchor bolt installation", "M20", {"base_hole_D": 28, "L3": 40, "embed_hooked": [200, 400]}),
        ("Anchor bolt installation", "M160", {"base_hole_D": 175, "embed_hooked": None}),
        ("GB/T 68", "M8", {"dk": 15.8, "k": 4.65, "n": 2, "t_min": 1.8}),
        ("GB/T 70.3", "M8", {"dk": 17.92, "k": 4.96, "s": 5, "t_min": 3}),
        ("GB/T 70.3", "M20", {"dk": 40.32, "k": 10.16, "s": 12}),
        ("GB/T 71", "M8", {"n": 1.2, "t_max": 2.5, "dt_max": 2, "dp_max": 5.5, "z_75": 4.3}),
        ("GB/T 77", "M8", {"dp_max": 5.5, "dt_max": 2, "dz_max": 5, "e_min": 4.583, "s": 4}),
        ("GB/T 152.1", "4", {"d0_fine": 4.1, "d0_coarse": None}),
        ("GB/T 152.1", "20", {"d0_fine": None, "d0_coarse": 21.5}),
        ("Rivet spacing", "pitch_outer", {"min_chain": 3, "min_staggered": 3.5, "max_d0": 8, "max_delta": 12}),
        ("Rivet spacing", "edge_e1", {"min_chain": 2, "max_d0": 4, "max_delta": 8}),
        ("Rivet spacing", "edge_e2_rolled", {"min_chain": 1.2}),
        ("GB/T 867", "8", {"dk": 14.35, "k": 5.04, "R": 8, "r": 0.3}),
        ("GB/T 12618.1", "4", {"dk_max": 8.4, "k_max": 1.7, "hole_max": 4.2, "hole_min": 4.1, "shear_10_N": 850, "tensile_10_N": 1200}),
        ("GB/T 1800.2", "f7", {"kind": "shaft", "grade": 7}),
        ("GB/T 1144", "6x26x30x6", {"series": "light", "N": 6, "C": 0.3, "r": 0.2, "d1_min": 24.5, "a_min": 3.8}),
        ("GB/T 1144", "8x32x38x6", {"series": "medium", "C": 0.4, "r": 0.3, "d1_min": 29.4, "a_min": 1.0}),
        ("GB/T 1144 tolerances", "general/sliding", {"hole_d": "H7", "hole_D": "H10", "hole_B": "H9", "hole_B_hardened": "H11", "shaft_d": "f7", "shaft_D": "a11", "shaft_B": "d10"}),
        ("GB/T 12618.1", "6.4", {"lengths": [12, 16, 20, 25, 30], "grip": [[3, 6], [6, 10], [10, 14], [14, 18], [18, 23]], "b_extra": 5.5}),
        ],
)
def test_published_values(std, key, expected):
    row = L.get(std, key)
    assert row is not None, f"{std} {key} missing"
    assert {k: row[k] for k in expected} == expected


def test_limit_deviations_as_printed():
    # page images v1 p992 (table 2-2-30) and p1000 (table 2-2-37)
    ranges = lambda zone: {(o, t): (up, lo) for o, t, up, lo in L.get("GB/T 1800.2", zone)["ranges"]}  # noqa: E731 - local lookup
    assert ranges("f7")[(18, 30)] == (-20, -41) and ranges("f8")[(50, 80)] == (-30, -76)
    assert ranges("r6")[(50, 65)] == (60, 41) and ranges("r5")[(65, 80)] == (56, 43)


def test_coarse_series_is_exactly_gbt193():
    coarse = sorted(r["d"] for r in L.rows("GB/T 196") if r["coarse"])
    assert coarse == [1, 1.1, 1.2, 1.4, 1.6, 1.8, 2, 2.2, 2.5, 3, 3.5, 4, 4.5, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20,
                      22, 24, 27, 30, 33, 36, 39, 42, 45, 48, 52, 56, 60, 64]
    assert L.get("GB/T 196", "M15") is None and L.get("GB/T 196", "M15x1.5") is not None  # fine pitch only


def test_catalogue_counts_rows():
    cat = {s["id"]: s for s in L.catalogue()}
    assert cat["GB/T 276"]["rows"] > 200
    assert L.standard("GB/T 276")["source"]["volume"] == 2


def test_disc_and_leaf_values_checked_against_page_images():
    # Vol. 3 page images 583 (12-6-2), 590 (12-6-8), 617 (12-11-1).
    a50 = L.get("GB/T 1972", "A50")
    assert {k: a50[k] for k in ("D", "d", "t", "h0", "H0", "P", "f")} == {
        "D": 50, "d": 25.4, "t": 3, "h0": 1.1, "H0": 4.1, "P": 12000, "f": 0.83}
    assert L.get("GB/T 1972", "A8")["P"] == 210
    assert L.get("GB/T 1972", "A112")["H0"] == 8.5
    assert len(L.rows("GB/T 1972")) == 22
    assert L.get("Disc spring guide clearance", "26")["clearance"] == 0.4
    assert L.get("Leaf spring sections", "60")["thicknesses"] == [5, 6, 7, 8, 9, 10, 11, 12, 13, 16]
    assert L.get("Leaf spring sections", "45")["thicknesses"] == [5, 6, 11]
    assert L.get("Leaf spring sections", "150")["thicknesses"] == [16, 20, 25, 30]


def test_trapezoidal_values_checked_against_page_images():
    # Vol. 2 page images 46-47 (tables 6-1-7, 6-1-8) and 50 (6-1-11).
    pick = lambda r: {k: r[k] for k in ("d2", "D4", "d3", "D1")}  # noqa: E731 - local selector
    assert pick(L.get("GB/T 5796.3", "Tr24x5")) == {"d2": 21.5, "D4": 24.5, "d3": 18.5, "D1": 19}
    assert pick(L.get("GB/T 5796.3", "Tr20x4")) == {"d2": 18, "D4": 20.5, "d3": 15.5, "D1": 16}
    assert pick(L.get("GB/T 5796.3", "Tr300x44")) == {"d2": 278, "D4": 302, "d3": 254, "D1": 256}
    assert L.get("GB/T 5796.3", "Tr22x5")["series"] == 2
    assert len(L.rows("GB/T 5796.3")) == 155
    printed = L.get("GB/T 5796.3", "Tr36x3")
    assert printed["D4"] == 26.5 and printed["status"] == "unverified"
    assert {k: L.get("GB/T 5796.1", "5")[k] for k in ("ac", "h3")} == {"ac": 0.25, "h3": 2.75}
    assert L.get("GB/T 5796.1", "44")["h3"] == 23
    e = L.get("Trapezoidal thread engagement", "11.2-22.4/4")
    assert (e["N_over"], e["N_upto"], e["L_over"]) == (15, 43, 43)


def test_ball_screw_values_checked_against_page_images():
    # Vol. 3 page images 746 (13-1-15), 757 (13-1-26), 761 (13-1-30).
    nut = L.get("JB/T 9893", "1605")
    assert [nut[k] for k in ("D1", "D", "D4", "B", "D5", "D6", "h")] == [28, 52, 38, 11, 5.5, 10, 5.7]
    assert L.get("JB/T 9893", "4010")["D"] == 107
    assert L.get("JB/T 9893", "16020")["h"] == 21.5
    fixed = L.get("JB/T 3162 fixed end", "16-DF")
    assert [fixed[k] for k in ("d", "M", "d1", "L1", "L2", "L")] == [12, "M12x1", 10, 44, 14, 82]
    assert L.get("JB/T 3162 fixed end", "20-QFC")["L1"] == 72
    support = L.get("JB/T 3162 support end", "6306")
    assert [support[k] for k in ("d0", "journal_d", "d2", "L1", "m", "n_min")] == [40, 30, 28.6, 20.3, 1.3, 3.5]
    assert L.get("JB/T 3162 support end", "6318")["L1"] == 45.7


def test_linear_guide_mounting_values_from_page_1347():
    r = L.get("JB/T 7175.3", "20")
    assert [r[k] for k in ("H", "W", "C", "L", "M", "phi", "B", "F", "d")] == [30, 21.5, 53, 40, "M6", 6, 20, 60, 6]
    assert L.get("JB/T 7175.3", "25")["B"] == 23
    r = L.get("JB/T 7175.3", "65")
    assert [r[k] for k in ("H", "W", "C", "L", "B", "F", "d")] == [90, 53.5, 142, 110, 63, 150, 18]
    assert len(L.rows("JB/T 7175.3")) == 7


def test_hydraulic_cylinder_values_from_volume_5_page_images():
    assert L.get("GB/T 2348", "bore 63")["preferred"] and not L.get("GB/T 2348", "bore 90")["preferred"]
    assert L.get("GB/T 2348", "rod 36")["value"] == 36
    assert L.get("GB/T 2349", "200")["priority"] == 1 and L.get("GB/T 2349", "220")["priority"] == 2
    p = L.get("GB/T 2878.1", "M22x1.5")
    assert [p[k] for k in ("d2_wide", "d2_narrow", "d3", "d4", "d5", "L1", "L2", "L3", "L4", "Z")] == [33, 29, 14, 27.5, 23.8, 2.4, 18, 2, 15.5, 15]
    r = L.get("Tie-rod hydraulic cylinder", "80")
    assert [r[k] for k in ("MM_B", "MM_C", "DD", "E", "TG", "HL", "ZJ", "FL", "XD", "CD", "EE_02")] == [45, 35, "M16x1.5", 110, 81, 184, 219, 72, 291, 31.5, "M22x1.5"]
    assert L.get("Tie-rod hydraulic cylinder", "63")["status"] == "unverified"
    assert len(L.rows("Tie-rod hydraulic cylinder")) == 14


def test_iso_4401_faces_from_page_572():
    r = L.get("ISO 4401", "03 P")
    assert (r["x"], r["y"], r["d"]) == (21.5, 25.9, 6)
    assert (L.get("ISO 4401", "03 F2")["y"], L.get("ISO 4401", "03 F3")["y"]) == (-0.75, 31.75)
    assert (L.get("ISO 4401", "05 T")["x"], L.get("ISO 4401", "05 T")["y"]) == (3.2, 32.5)
    assert L.get("ISO 4401", "05-II TB")["x"] == 50.8 and L.get("ISO 4401", "05 F3")["d"] == "M6"
    assert len(L.rows("ISO 4401")) == 25


def test_tank_values_from_volume_5_page_images():
    assert [r["value"] for r in L.rows("JB/T 7938")][:9] == [2.5, 4.0, 6.3, 10, 16, 25, 40, 63, 100]
    r = L.get("EF air breather", "EF3-40")
    assert [r[k] for k in ("A", "B", "a", "b", "c", "screw")] == [120, 55, 55, 66.5, 80, "M5x14"]
    r = L.get("TF suction filter", "TF-100")
    assert [r[k] for k in ("L1", "L2", "L3", "H", "M", "D", "A", "B", "d")] == [188, 98, 40, 33, "M42x2", 75, 90, 70.7, 9]
    assert L.get("TF suction filter", "TF-160")["d"] == 11


def test_pneumatic_values_from_volume_5_page_images():
    r = L.get("ISO 15552", "50")
    assert [r[k] for k in ("A", "B", "E", "KK", "l8", "RT", "TG", "WH", "FB", "MF", "TF", "R", "W", "ZF", "ZM")] == [32, 40, 70, "M16x1.5", 106, "M8", 46.5, 37, 9, 12, 90, 45, 25, 155, 180]
    assert L.get("ISO 15552", "160")["status"] == "unverified"  # B printed 55 single-rod, 65 double-rod and flange D
    p = L.get("ISO 15552 profile cylinder", "50")
    assert [p[k] for k in ("MM", "EE", "E", "L2", "ZJ", "PL", "flange_E", "flange_UF")] == [20, "G1/4", 64, 106, 143, 14, 65, 110]
    assert [L.get("GB/T 7307", "G1/4")[k] for k in ("n", "d", "d1")] == [19, 13.157, 11.445]
    assert [L.get("Vacuum cup", "40")[k] for k in ("thread", "effective_diameter", "force_07", "volume")] == ["M6x1", 26.5, 69.6, 1.566]
    assert len(L.rows("GB/T 7307")) == 24 and len(L.rows("ISO 15552 profile cylinder")) == 7


def test_piping_values_from_volume_2_and_5_page_images():
    for pn, expected in [(10, [505, 460, 22, 26, 400, 412]), (16, [520, 470, 26, 30, 400, 412])]:
        r = L.get("GB/T 9116", f"DN350 PN{pn}")
        assert [r[k] for k in ("D", "K", "L", "C", "N_I", "N_II")] == expected
    for series, expected in [("L", ["M18x1.5", 10, 24, 32, 8, 17]), ("S", ["M20x1.5", 8, 26, 35, 9, 17])]:
        r = L.get("GB/T 3737", f"{series}12")
        assert [r[k] for k in ("D", "d1", "L7", "L7c", "l5", "S2_forged")] == expected
