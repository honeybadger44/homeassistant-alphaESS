

from custom_components.alphaess_system.model import aggregate


def test_energy_rejects_yesterday_and_independent_scope_sums_only_complete_values():
    units = {
        "master": {"energy": {"theDate": "2026-12-17", "eCharge": 2}, "power": {"pgrid": 1}},
        "follower": {"energy": {"theDate": "2026-12-16", "eCharge": 3}, "power": {"pgrid": 2}},
    }
    result = aggregate(units, {}, "sum", "2026-12-17")
    assert result["daily_charge"] is None
