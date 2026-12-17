from datetime import datetime

import pytest

from custom_components.alphaess_system.model import aggregate, build_schedule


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


def test_quarter_hour_window_across_midnight_and_disabled_opposite_period():
    request = build_schedule("MASTER", "charge", 500, 30, 90, datetime.fromisoformat("2026-12-17T23:52:00+10:30"))
    assert request["start"].isoformat() == "2026-12-18T00:00:00+10:30"
    assert request["end"].isoformat() == "2026-12-18T00:30:00+10:30"
    body = request["payload"]
    assert body["sysSn"] == "MASTER"
    assert body["gridChargeCycle"] == 1 and body["ctrDisCycle"] == 0
    assert body["chargeTimeList"][0] == {
        "beginTime": "00:00",
        "endTime": "00:30",
        "chargePower": 500,
        "chargeLimit": 90,
    }
    assert body["dischargeTimeList"][0]["beginTime"] == "00:30"
    assert body["dischargeTimeList"][0]["endTime"] == "00:45"


@pytest.mark.parametrize(
    "power,duration,soc", [(0, 15, 50), (500, 5, 50), (500, 15, 9), (float("nan"), 15, 50), (True, 15, 50)]
)
def test_invalid_request_rejected_before_any_network(power, duration, soc):
    with pytest.raises(ValueError):
        build_schedule("MASTER", "discharge", power, duration, soc, datetime.now().astimezone())
