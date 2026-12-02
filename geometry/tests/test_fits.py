"""Fits and rectangular splines: GB/T 1800.2 limit deviations give the clearance or interference of a
fitted pair; GB/T 1144 sizes and the tolerance zones of table 6-3-43 give a spline pair and its fits."""

from forgespec_geo.analysis import analyze
from forgespec_geo.fits import fit

from test_assemblies import custom, design, gaps
from test_fasteners import checks, params


def one(pid, family, **v):
    return design([custom(pid, family, **v)], [(pid, pid, 1)], [])


def test_fit_limits_from_the_deviation_tables():
    # H7 at 50-80: +30/0; s6 at 50-65: +72/+53 -> min interference 23, max 72 µm
    f = fit(60, "H7", "s6")
    assert (f["kind"], -f["max_clearance"], -f["min_clearance"]) == ("interference", 23, 72)
    # H7 at 30-50: +25/0; g6 at 30-50: -9/-25 -> clearance 9..50 µm
    f = fit(40, "H7", "g6")
    assert (f["kind"], f["min_clearance"], f["max_clearance"]) == ("clearance", 9, 50)
    assert fit(40, "H7", "h6")["min_clearance"] == 0  # h is derived: es = 0, ei = -IT6 (16)
    assert fit(40, "H7", "k6")["kind"] == "transition"


def test_shrink_fit_and_clearance_fit_checks():
    shrink = one("ring", "fitted_pair", nominal_diameter_mm=60, shaft_zone="s6", fit_intent="interference", fit_length_mm=50, hub_outer_diameter_mm=100)
    c = checks(shrink)
    assert c["ring:interference_designed"]["status"] == "pass" and "interference 23..72" in c["ring:interference_designed"]["message"]
    bush = one("bush", "fitted_pair", nominal_diameter_mm=40, shaft_zone="g6", fit_length_mm=30, hub_outer_diameter_mm=55, shaft_length_mm=80)
    assert checks(bush)["bush:clearance_positive"]["status"] == "pass"
    # g6 is a clearance fit: an interference intent conflicts, and an unknown zone offers preferred fits
    assert "ring:shaft_zone:conflict" in gaps(analyze(one("ring", "fitted_pair", nominal_diameter_mm=60, shaft_zone="g6", fit_intent="interference",
                                                          fit_length_mm=50, hub_outer_diameter_mm=100)))
    assert "ring:shaft_zone:conflict" in gaps(analyze(one("ring", "fitted_pair", nominal_diameter_mm=60, shaft_zone="w6", fit_length_mm=50, hub_outer_diameter_mm=100)))


def test_spline_pair_from_gb_t_1144():
    d = one("sp", "spline_joint", designation="6x26x30x6", hub_heat_treated="yes", shaft_length_mm=80, hub_length_mm=40, hub_outer_diameter_mm=50)
    p = params(analyze(d), "sp")
    # table 6-3-40: 6x26x30x6 is light series, C 0.3, r 0.2; table 6-3-43 general sliding: H7/f7, H10/a11, slot H11 after heat treatment / d10
    assert (p["series"], p["chamfer_mm"], p["spline_pair"]) == ("light", 0.3, "6x26H7/f7x30H10/a11x6H11/d10 GB/T 1144-2001")
    assert "x6H9/d10" in params(analyze(one("sp", "spline_joint", designation="6x26x30x6", shaft_length_mm=80, hub_length_mm=40,
                                                hub_outer_diameter_mm=50)), "sp")["spline_pair"]  # broached, not heat treated: H9
    c = checks(d)
    assert c["sp:spline_from_standard"]["status"] == "pass", c["sp:spline_from_standard"]["message"]
    # the suite prompt calls 6x26x30x6 medium series: the table says light (medium d 26 is 6x26x32x6)
    r = analyze(one("sp", "spline_joint", designation="6x26x30x6", series="medium", shaft_length_mm=80, hub_length_mm=40, hub_outer_diameter_mm=50))
    assert "sp:series:conflict" in gaps(r)
    assert "sp:designation:conflict" in gaps(analyze(one("sp", "spline_joint", designation="6x26x31x6", shaft_length_mm=80, hub_length_mm=40, hub_outer_diameter_mm=50)))
