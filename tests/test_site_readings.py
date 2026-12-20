from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from custom_components.alphaess_system.sensor import Reading


def runtime():
    entry = SimpleNamespace(data={"master": "M", "follower": "F", "master_capacity": 19.2, "follower_capacity": 19.2})
    portal = MagicMock()
    portal.entry, portal.last_update_success = entry, True
    portal.data = {
        "battery_w": -1390,
        "soc": 60.8,
        "grid_w": 0,
        "home_w": 0,
        "solar_w": 0,
        "observed_at": datetime.now(UTC).isoformat(),
    }
    api = MagicMock()
    api.entry, api.data = entry, {"battery_power": -2107, "soc": 61, "home_power": -1338, "daily_charge": 0.5}
    grid = MagicMock()
    grid.entry, grid.last_update_success = entry, True
    grid.data = {
        "grid_w": 0,
        "phase_l1_w": -100,
        "phase_l2_w": 50,
        "phase_l3_w": 50,
        "observed_at": datetime.now(UTC).isoformat(),
        "timestamp_basis": "retrieved_at",
    }
    return SimpleNamespace(portal=portal, coordinator=api, grid=grid)


def test_live_values_are_exact_site_values_without_sum_or_average():
    obj = runtime()
    assert Reading(obj, "battery_power").native_value == -1390
    assert Reading(obj, "soc").native_value == 60.8
    assert Reading(obj, "home_power").native_value == 0
    assert Reading(obj, "battery_power").coordinator is obj.portal
    assert Reading(obj, "daily_charge").coordinator is obj.coordinator
    assert Reading(obj, "capacity").native_value == 38.4


def test_portal_failure_does_not_fall_back_to_combining_inverter_power():
    obj = runtime()
    obj.portal.last_update_success = False
    assert not Reading(obj, "battery_power").available
    obj.portal = None
    assert Reading(obj, "battery_power").native_value is None


def test_negative_home_consumption_is_unknown_but_raw_site_value_is_retained():
    obj = runtime()
    obj.portal.data["home_w"] = -1338
    entity = Reading(obj, "home_power")
    assert entity.native_value is None and not entity.available
    assert obj.portal.data["home_w"] == -1338


def test_old_site_observation_is_not_published_as_live():
    obj = runtime()
    obj.portal.data["observed_at"] = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    assert not Reading(obj, "battery_power").available


def test_latest_directional_grid_sensors_split_before_any_average():
    obj = runtime()
    obj.grid.data["grid_w"] = -500
    assert Reading(obj, "grid_import_power").native_value == 0
    assert Reading(obj, "grid_export_power").native_value == 500
    obj.grid.data["grid_w"] = None
    assert Reading(obj, "grid_import_power").native_value is None
    assert Reading(obj, "grid_export_power").native_value is None


def test_grid_uses_master_phase_total_independently_of_portal():
    obj = runtime()
    obj.portal.data["grid_w"] = 9999
    obj.grid.data["grid_w"] = -8
    reading = Reading(obj, "grid_export_power")
    assert reading.native_value == 8 and reading.coordinator is obj.grid
    assert reading.extra_state_attributes["measurement_source"] == "official_master_phase_sum"
    obj.grid.last_update_success = False
    assert not reading.available
    assert Reading(obj, "battery_power").available


async def test_official_api_only_polls_daily_counters_not_individual_power():
    from custom_components.alphaess_system.coordinator import Coordinator

    entry = SimpleNamespace(
        data={
            "master": "M",
            "follower": "F",
            "master_capacity": 19.2,
            "follower_capacity": 19.2,
            "site_scope": "master",
        },
        async_on_unload=MagicMock(),
    )
    api = SimpleNamespace(blocked=False, call=AsyncMock(return_value={"data": {"eCharge": 0.5}}))
    obj = Coordinator(MagicMock(), entry, api)
    await obj._async_update_data()
    assert all(call.args[0] == "getOneDateEnergyBySn" for call in api.call.await_args_list)
    assert len(api.call.await_args_list) == 1
