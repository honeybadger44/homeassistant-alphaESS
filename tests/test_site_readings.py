from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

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


@pytest.mark.parametrize(
    "key", ["soc", "battery_power", "grid_power", "grid_import_power", "grid_export_power", "home_power", "solar_power"]
)
async def test_latest_reading_timer_expires_stale_values_without_network_requests(key):
    from unittest.mock import patch

    from homeassistant.core import HassJob, HassJobType

    obj = runtime()
    entity = Reading(obj, key)
    observed = datetime.fromisoformat(entity.coordinator.data["observed_at"])
    entity.hass = MagicMock()
    entity.async_on_remove = MagicMock()
    availability = []
    entity.async_write_ha_state = MagicMock(side_effect=lambda: availability.append(entity.available))
    with (
        patch("custom_components.alphaess_system.sensor.SystemEntity.async_added_to_hass", new_callable=AsyncMock),
        patch("custom_components.alphaess_system.sensor.async_track_time_interval") as timer,
        patch("custom_components.alphaess_system.sensor.datetime", wraps=datetime) as clock,
    ):
        await entity.async_added_to_hass()
        tick = timer.call_args.args[1]
        assert HassJob(tick).job_type is HassJobType.Callback
        assert timer.call_args.args[2] == timedelta(seconds=30)
        clock.now.return_value = observed + timedelta(seconds=179)
        tick(clock.now.return_value)
        clock.now.return_value = observed + timedelta(seconds=181)
        tick(clock.now.return_value)
        assert availability == [True, False]
        # A new observation recovers availability without reloading the entity.
        entity.coordinator.data["observed_at"] = clock.now.return_value.isoformat()
        tick(clock.now.return_value)
        assert availability[-1] is True
    entity.async_on_remove.assert_called_once_with(timer.return_value)
    for coordinator in (obj.portal, obj.grid, obj.coordinator):
        coordinator.async_request_refresh.assert_not_called()


async def test_daily_counters_do_not_install_live_freshness_timers():
    from unittest.mock import patch

    entity = Reading(runtime(), "daily_charge")
    with (
        patch("custom_components.alphaess_system.sensor.SystemEntity.async_added_to_hass", new_callable=AsyncMock),
        patch("custom_components.alphaess_system.sensor.async_track_time_interval") as timer,
    ):
        await entity.async_added_to_hass()
    timer.assert_not_called()


def test_incomplete_vendor_home_and_solar_are_optional_diagnostics():
    from homeassistant.const import EntityCategory

    for key in ("home_power", "solar_power"):
        entity = Reading(runtime(), key)
        assert entity.name.startswith("AlphaESS-reported")
        assert entity.entity_category is EntityCategory.DIAGNOSTIC
        assert not entity.entity_registry_enabled_default
        assert "separate SolaX" in entity.extra_state_attributes["measurement_note"]
    assert Reading(runtime(), "battery_power").entity_registry_enabled_default


@pytest.mark.parametrize("state,confirmed", [("idle", False), ("charging", True)])
def test_control_attributes_distinguish_last_request_from_live_dispatch(state, confirmed):
    from custom_components.alphaess_system.sensor import Status

    obj = runtime()
    obj.controller = SimpleNamespace(
        state=state,
        record={"action": "charge", "power": 2800, "start": 1000, "end": 1600, "target_soc": 90, "phase": "completed"},
        error=None,
        execution_confirmed=confirmed,
        mode_verified=True,
        latest={"dispatching": confirmed, "dispatch_action": "Charge" if confirmed else None, "working_mode": "SelfConsumption"},
    )
    entity = Status(obj)
    attrs = entity.extra_state_attributes
    assert entity.native_value == state
    assert attrs["last_request_action"] == "charge"
    assert attrs["last_request_power_w"] == 2800
    assert attrs["dispatching"] is confirmed
    assert attrs["execution_confirmed"] is confirmed
    assert attrs["dispatch_action"] == ("Charge" if confirmed else None)
    assert not {"action", "requested_power_w", "target_soc"} & attrs.keys()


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
