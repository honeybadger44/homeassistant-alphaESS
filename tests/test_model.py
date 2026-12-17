

from custom_components.alphaess_system.model import aggregate


def test_capacity_weighted_soc_and_single_meter():
    units = {
        "master": {"power": {"soc": 80, "pbat": 1000, "pgrid": 2500, "pload": 3500, "ppv": 0}},
        "follower": {"power": {"soc": 20, "pbat": 500, "pgrid": 2500, "pload": 3500, "ppv": 0}},
    }
    result = aggregate(units, {"master": 10, "follower": 20}, "master", "2026-12-17")
    assert result["soc"] == 40
    assert result["battery_power"] == 1500
    assert result["grid_power"] == 2500
    assert result["capacity"] == 30


def test_missing_unit_does_not_make_partial_battery_total_or_zero():
    result = aggregate(
        {"master": {"power": {"soc": 20, "pbat": 500}}}, {"master": 10, "follower": 10}, "master", "2026-12-17"
    )
    assert result["soc"] is None and result["battery_power"] is None


def test_energy_rejects_yesterday_and_independent_scope_sums_only_complete_values():
    units = {
        "master": {"energy": {"theDate": "2026-12-17", "eCharge": 2}, "power": {"pgrid": 1}},
        "follower": {"energy": {"theDate": "2026-12-16", "eCharge": 3}, "power": {"pgrid": 2}},
    }
    result = aggregate(units, {}, "sum", "2026-12-17")
    assert result["grid_power"] == 3
    assert result["daily_charge"] is None
