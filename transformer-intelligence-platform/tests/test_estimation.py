import math

from tip.analysis import status_for
from tip.estimation import calibration, percentile, raw_peak_kva


def test_utilization_example_from_the_brief_notes():
    # 400 kVA load on a 500 kVA transformer is 80 %
    assert math.isclose(400 / 500 * 100, 80.0)


def test_status_boundaries():
    assert status_for(59.9) == "NORMAL"
    assert status_for(60.0) == "MODERATE"
    assert status_for(79.9) == "MODERATE"
    assert status_for(80.0) == "HIGH"
    assert status_for(90.0) == "CRITICAL"
    assert status_for(99.9) == "CRITICAL"
    assert status_for(100.0) == "OVERLOAD"
    assert status_for(130.0) == "OVERLOAD"


def test_no_customers_gives_no_estimate():
    assert raw_peak_kva([]) is None


def test_more_customers_means_more_load():
    a = raw_peak_kva([("RESIDENTIAL", 200)] * 50)
    b = raw_peak_kva([("RESIDENTIAL", 200)] * 100)
    assert b > a > 0


def test_group_peak_per_customer_falls_as_group_grows():
    # diversity: customers do not all peak together
    small = raw_peak_kva([("RESIDENTIAL", 200)] * 5) / 5
    large = raw_peak_kva([("RESIDENTIAL", 200)] * 500) / 500
    assert large < small


def test_calibration_recovers_a_known_bias():
    pairs = [(200.0, 100.0), (400.0, 200.0), (300.0, 150.0), (100.0, 50.0), (500.0, 250.0)]
    c = calibration(pairs)
    assert c["calibrated"] and math.isclose(c["factor"], 2.0)
    assert c["band"] == 0.10  # perfect fit is limited to the minimum band


def test_calibration_refuses_with_too_few_pairs():
    c = calibration([(100.0, 100.0), (120.0, 100.0)])
    assert not c["calibrated"] and c["factor"] == 1.0 and c["band"] > 0.3


def test_percentile_matches_simple_cases():
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([10], 99) == 10
    assert math.isclose(percentile([0, 10], 50), 5.0)
