import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


async def test_new_setup_stores_api_credentials_and_roles_without_writes():
    from custom_components.alphaess_system.config_flow import Flow

    flow = Flow()
    flow.hass, flow.context = MagicMock(), {}
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    with (
        patch("custom_components.alphaess_system.config_flow.ApiClient") as client,
        patch("custom_components.alphaess_system.config_flow.async_get_clientsession"),
    ):
        client.return_value.call = AsyncMock(return_value={"data": [{"sysSn": "M"}, {"sysSn": "F"}]})
        result = await flow.async_step_user({"app_id": "test-app", "app_secret": "test-secret"})
    assert result["step_id"] == "system"
    assert client.return_value.call.await_args.args == ("getEssList", {})
    result = await flow.async_step_system(
        {"master": "M", "follower": "F", "master_capacity": 19.2, "follower_capacity": 19.2, "site_scope": "master"}
    )
    assert result["data"]["master"] == "M" and result["title"] == "AlphaESS System"


async def test_power_polling_and_cached_energy_without_configuration_reads():
    from custom_components.alphaess_system.coordinator import Coordinator

    entry = MagicMock()
    entry.data = {
        "master": "M",
        "follower": "F",
        "master_capacity": 19.2,
        "follower_capacity": 19.2,
        "site_scope": "master",
    }
    client = MagicMock(blocked=False)
    client.call = AsyncMock(
        side_effect=[
            {"data": {"soc": 50, "pbat": 500}},
            {"data": {"soc": 60, "pbat": 300}},
            {"data": {}},
            {"data": {}},
            {"data": {"soc": 50, "pbat": 500}},
            {"data": {"soc": 60, "pbat": 300}},
        ]
    )
    obj = Coordinator(MagicMock(), entry, client)
    a = await obj._async_update_data()
    await obj._async_update_data()
    assert a["soc"] == 55 and a["battery_power"] == 800
    assert [x.args[0] for x in client.call.await_args_list].count("getOneDateEnergyBySn") == 2
    assert all(x.args[0] in {"getLastPowerData", "getOneDateEnergyBySn"} for x in client.call.await_args_list)


def test_all_entities_share_one_device_and_no_follower_controls():
    from custom_components.alphaess_system.entity import SystemEntity

    coordinator = MagicMock()
    coordinator.entry = SimpleNamespace(entry_id="entry", data={"master": "M", "follower": "F"})
    first = SystemEntity(coordinator, "soc", "Battery SOC")
    second = SystemEntity(coordinator, "charge", "Charge")
    assert first.device_info == second.device_info
    assert len(first.device_info["identifiers"]) == 1
    assert first.unique_id != second.unique_id


def test_new_package_identity():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "custom_components/alphaess_system/manifest.json").read_text())
    assert manifest["domain"] == "alphaess_system" and manifest["name"] == "AlphaESS System"
    assert not (root / "custom_components/alphaess").exists()


async def test_diagnostics_never_return_credentials_or_member_serials():
    from custom_components.alphaess_system.diagnostics import async_get_config_entry_diagnostics

    runtime = SimpleNamespace(
        coordinator=SimpleNamespace(units={"master": {"power": {"soc": 50}}, "follower": {}}, last_update_success=True),
        controller=SimpleNamespace(state="scheduled", record={"payload": {"sysSn": "PRIVATE"}}),
    )
    entry = SimpleNamespace(entry_id="entry", data={"app_secret": "SECRET", "master": "PRIVATE"})
    hass = SimpleNamespace(data={"alphaess_system": {"entry": runtime}})
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert "SECRET" not in str(result) and "PRIVATE" not in str(result)


async def test_service_rejects_unloaded_entry_without_writing():
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.alphaess_system.actions import register

    hass = MagicMock()
    hass.services.has_service.return_value = False
    hass.data = {"alphaess_system": {}}
    register(hass)
    handler = next(c.args[2] for c in hass.services.async_register.call_args_list if c.args[1] == "charge")
    with pytest.raises(HomeAssistantError):
        await handler(SimpleNamespace(data={"config_entry_id": "bad", "power": 500, "duration": 15, "target_soc": 90}))


async def test_setup_keeps_recovery_timer_when_telemetry_is_unavailable():
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.alphaess_system import async_setup_entry

    hass, entry = MagicMock(), MagicMock()
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(return_value={"phase": "idle"})
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry.data = {"app_id": "app", "app_secret": "test-secret", "master": "M", "follower": "F"}
    entry.options = {}
    entry.entry_id = "entry"
    with (
        patch("custom_components.alphaess_system.async_get_clientsession"),
        patch("custom_components.alphaess_system.ApiClient"),
        patch("custom_components.alphaess_system.Coordinator") as cls,
        patch("custom_components.alphaess_system.async_track_time_interval") as track,
    ):
        cls.return_value.async_config_entry_first_refresh = AsyncMock(
            side_effect=ConfigEntryNotReady("follower offline")
        )
        cls.return_value.async_refresh = AsyncMock()
        cls.return_value.last_update_success = False
        assert await async_setup_entry(hass, entry)
    assert "entry" in hass.data["alphaess_system"]
    assert track.called


def test_soc_cutoff_requires_both_power_requests_after_start_not_energy_completion():
    from datetime import UTC, datetime, timedelta

    from custom_components.alphaess_system.coordinator import Coordinator

    entry = MagicMock()
    obj = Coordinator(MagicMock(), entry, MagicMock())
    start = datetime(2026, 12, 17, 10, 15, tzinfo=UTC)
    obj.data, obj.last_update_success = {"soc": 95}, True
    obj.power_sample_at = {"master": start - timedelta(seconds=5), "follower": start + timedelta(seconds=5)}
    obj.last_success = start + timedelta(seconds=30)
    assert obj.fresh_soc(start + timedelta(seconds=30), start.isoformat()) is None
    obj.power_sample_at["master"] = start + timedelta(seconds=20)
    assert obj.fresh_soc(start + timedelta(seconds=30), start.isoformat()) == 95
    assert obj.fresh_soc(start + timedelta(minutes=10), start.isoformat()) is None


async def test_poll_crossing_midnight_does_not_publish_yesterdays_energy_as_today():
    from datetime import UTC, datetime

    from custom_components.alphaess_system.coordinator import Coordinator

    clock = [datetime(2026, 12, 17, 23, 59, 50, tzinfo=UTC)]
    client, entry = MagicMock(blocked=False), MagicMock()
    entry.data = {
        "master": "M",
        "follower": "F",
        "master_capacity": 19.2,
        "follower_capacity": 19.2,
        "site_scope": "master",
    }

    async def call(endpoint, params):
        if endpoint == "getOneDateEnergyBySn":
            result = {"data": {"theDate": params["queryDate"], "eCharge": 99}}
            clock[0] = datetime(2026, 12, 18, 0, 0, 5, tzinfo=UTC)
            return result
        return {"data": {"soc": 50, "pbat": 0}}

    client.call = call
    obj = Coordinator(MagicMock(), entry, client)
    with patch("custom_components.alphaess_system.coordinator.dt_util.now", side_effect=lambda: clock[0]):
        result = await obj._async_update_data()
    assert result["daily_charge"] is None


async def test_unload_stops_timer_and_drains_controller_before_removing_runtime():
    import asyncio

    from custom_components.alphaess_system import async_unload_entry

    hass = MagicMock()
    entry = SimpleNamespace(entry_id="entry")
    began, release = asyncio.Event(), asyncio.Event()

    async def close():
        began.set()
        await release.wait()

    runtime = SimpleNamespace(unsubscribe=MagicMock(), controller=SimpleNamespace(close=close))
    hass.data = {"alphaess_system": {"entry": runtime}}
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    task = asyncio.create_task(async_unload_entry(hass, entry))
    await began.wait()
    assert runtime.unsubscribe.called and not task.done()
    assert "entry" in hass.data["alphaess_system"]
    release.set()
    assert await task
    assert "entry" not in hass.data["alphaess_system"]
