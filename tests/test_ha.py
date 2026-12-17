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
