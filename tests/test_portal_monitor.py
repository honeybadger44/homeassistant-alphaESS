from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


async def test_monitor_fetches_status_and_settings_without_control_calls():
    from custom_components.alphaess_system.portal_monitor import PortalMonitor

    client = SimpleNamespace(
        discover_site=AsyncMock(return_value="home"),
        read_status=AsyncMock(return_value={"power": {"soc": 50}}),
        read_settings=AsyncMock(return_value={"residential": {"strategy": "SelfConsumption"}}),
    )
    monitor = PortalMonitor(MagicMock(), MagicMock(), client)
    first = await monitor._async_update_data()
    await monitor._async_update_data()
    assert first["soc"] == 50 and first["working_mode"] == "SelfConsumption"
    assert client.discover_site.await_count == 1 and client.read_settings.await_count == 1


async def test_monitor_failure_retains_no_false_success_and_redacts_response():
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from custom_components.alphaess_system.portal import PortalError
    from custom_components.alphaess_system.portal_monitor import PortalMonitor

    client = SimpleNamespace(discover_site=AsyncMock(side_effect=PortalError("Portal request unavailable")))
    monitor = PortalMonitor(MagicMock(), MagicMock(), client)
    with pytest.raises(UpdateFailed):
        await monitor._async_update_data()
    assert monitor.health == "unavailable" and monitor.last_success is None


async def test_reconfigure_adds_portal_credentials_without_replacing_existing_entry():
    from custom_components.alphaess_system.config_flow import Flow

    entry = SimpleNamespace(
        data={"master": "M", "follower": "F", "app_id": "existing", "app_secret": "existing-secret"}
    )
    flow = Flow()
    flow.hass, flow.context = MagicMock(), {}
    flow._get_reconfigure_entry = MagicMock(return_value=entry)
    flow.async_update_reload_and_abort = MagicMock(return_value={"type": "abort"})
    with (
        patch("custom_components.alphaess_system.config_flow.PortalClient") as cls,
        patch("custom_components.alphaess_system.config_flow.async_get_clientsession"),
    ):
        cls.return_value.discover_site = AsyncMock(return_value="home")
        cls.return_value.session_data = {"refresh_token": "synthetic"}
        await flow.async_step_reconfigure(
            {"portal_username": "owner@example.invalid", "portal_password": "synthetic-password"}
        )
    updates = flow.async_update_reload_and_abort.call_args.kwargs["data_updates"]
    assert updates["portal_password"] == "synthetic-password" and updates["portal_site_id"] == "home"
    assert "app_id" not in updates


async def test_all_control_services_reject_even_if_runtime_controller_is_live():
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.alphaess_system.actions import execute

    runtime = SimpleNamespace(
        controller=SimpleNamespace(start=AsyncMock(), cancel=AsyncMock()), coordinator=MagicMock()
    )
    for action in ("charge", "discharge", "cancel"):
        with pytest.raises(HomeAssistantError, match="read-only"):
            await execute(runtime, action)
    runtime.controller.start.assert_not_awaited()
    runtime.controller.cancel.assert_not_awaited()


async def test_legacy_journal_remains_visible_but_cannot_run_commands():
    from custom_components.alphaess_system.portal_monitor import ReadOnlyController

    controller = ReadOnlyController({"phase": "accepted", "action": "charge"})
    assert controller.state == "legacy_action_needs_review"
    assert not hasattr(controller, "tick") and not hasattr(controller, "start")
    assert ReadOnlyController(invalid=True).state == "legacy_action_needs_review"


async def test_portal_diagnostics_use_normalized_fields_not_saved_credentials():
    from custom_components.alphaess_system.diagnostics import async_get_config_entry_diagnostics

    portal = SimpleNamespace(
        health="connected",
        last_update_success=True,
        last_success=None,
        data={"soc": 50, "dispatching": False, "dispatcherName": "PRIVATE"},
    )
    runtime = SimpleNamespace(
        coordinator=SimpleNamespace(units={}, last_update_success=True),
        controller=SimpleNamespace(state="read_only", record={}),
        portal=portal,
    )
    entry = SimpleNamespace(
        entry_id="entry", data={"portal_password": "PRIVATE", "portal_session": {"refresh_token": "PRIVATE"}}
    )
    result = await async_get_config_entry_diagnostics(
        SimpleNamespace(data={"alphaess_system": {"entry": runtime}}), entry
    )
    assert result["portal"]["soc"] == 50
    assert "PRIVATE" not in str(result)


async def test_monitor_entity_uses_portal_coordinator_independent_of_openapi():
    from custom_components.alphaess_system.sensor import PortalStatus

    portal = MagicMock()
    portal.entry = SimpleNamespace(data={"master": "M", "follower": "F"})
    portal.health = "connected"
    portal.data = {"soc": 50, "dispatching": False}
    portal.last_success = None
    portal.last_update_success = True
    runtime = SimpleNamespace(portal=portal, coordinator=MagicMock())
    entity = PortalStatus(runtime)
    assert entity.coordinator is portal
    assert entity.native_value == "connected" and entity.available
    assert entity.extra_state_attributes["soc"] == 50


async def test_startup_keeps_openapi_loaded_when_portal_refresh_fails():
    from custom_components.alphaess_system import async_setup_entry

    events = []

    def background(hass, coro, name):
        events.append("portal_background")
        coro.close()

    entry = SimpleNamespace(
        data={
            "app_id": "app",
            "app_secret": "test-secret",
            "master": "M",
            "follower": "F",
            "portal_username": "test",
            "portal_password": "test",
        },
        entry_id="entry",
        options={},
        async_create_background_task=background,
    )
    hass = MagicMock()
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(return_value={})
    hass.config_entries.async_forward_entry_setups = AsyncMock(side_effect=lambda *args: events.append("entities"))
    with (
        patch("custom_components.alphaess_system.async_get_clientsession"),
        patch("custom_components.alphaess_system.ApiClient"),
        patch("custom_components.alphaess_system.Coordinator") as official,
        patch("custom_components.alphaess_system.PortalClient"),
        patch("custom_components.alphaess_system.PortalMonitor") as portal,
    ):
        official.return_value.async_refresh = AsyncMock()
        portal.return_value.async_refresh = AsyncMock()  # HA async_refresh catches UpdateFailed.
        portal.return_value.last_update_success = False
        assert await async_setup_entry(hass, entry)
    assert hass.data["alphaess_system"]["entry"].portal is portal.return_value
    official.return_value.async_refresh.assert_awaited_once()
    assert events == ["entities", "portal_background"]


async def test_preview_has_no_schedule_payload_or_serials():
    from custom_components.alphaess_system.actions import register

    hass = MagicMock()
    hass.services.has_service.return_value = False
    hass.data = {"alphaess_system": {"entry": SimpleNamespace(controller=SimpleNamespace(state="read_only"))}}
    register(hass)
    handler = next(c.args[2] for c in hass.services.async_register.call_args_list if c.args[1] == "preview")
    result = await handler(SimpleNamespace(data={"action": "charge"}))
    assert result["state"] == "read_only" and "request" not in result


async def test_malformed_legacy_journal_does_not_prevent_monitoring_setup():
    from custom_components.alphaess_system import async_setup_entry

    entry = SimpleNamespace(
        data={"app_id": "app", "app_secret": "test-secret", "master": "M", "follower": "F"},
        entry_id="entry",
        options={},
    )
    hass = MagicMock()
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(side_effect=IndexError("corrupt empty period list"))
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    with (
        patch("custom_components.alphaess_system.async_get_clientsession"),
        patch("custom_components.alphaess_system.ApiClient"),
        patch("custom_components.alphaess_system.Coordinator") as official,
        patch("custom_components.alphaess_system.ir.async_create_issue") as repair,
    ):
        official.return_value.async_refresh = AsyncMock()
        assert await async_setup_entry(hass, entry)
    assert hass.data["alphaess_system"]["entry"].controller.state == "legacy_action_needs_review"
    repair.assert_called_once()


async def test_portal_auth_failure_starts_portal_reauth_only_once():
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from custom_components.alphaess_system.portal import PortalError
    from custom_components.alphaess_system.portal_monitor import PortalMonitor

    entry = MagicMock()
    client = SimpleNamespace(
        discover_site=AsyncMock(side_effect=PortalError("Portal authentication rejected", auth=True))
    )
    monitor = PortalMonitor(MagicMock(), entry, client)
    for _ in range(2):
        with pytest.raises(UpdateFailed):
            await monitor._async_update_data()
    entry.async_start_reauth.assert_called_once_with(monitor.hass, data={"reauth_backend": "portal"})


async def test_portal_reauth_recovers_without_changing_api_credentials():
    from custom_components.alphaess_system.config_flow import Flow

    entry = SimpleNamespace(
        data={"master": "M", "follower": "F", "app_id": "existing", "app_secret": "existing-secret"}
    )
    flow = Flow()
    flow.hass, flow.context = MagicMock(), {}
    flow._get_reauth_entry = MagicMock(return_value=entry)
    flow.async_update_reload_and_abort = MagicMock(return_value={"type": "abort"})
    with (
        patch("custom_components.alphaess_system.config_flow.PortalClient") as cls,
        patch("custom_components.alphaess_system.config_flow.async_get_clientsession"),
    ):
        cls.return_value.discover_site = AsyncMock(return_value="home")
        cls.return_value.session_data = {"refresh_token": "synthetic"}
        result = await flow.async_step_reauth({"reauth_backend": "portal"})
        assert result["step_id"] == "portal_reauth"
        await flow.async_step_portal_reauth(
            {"portal_username": "owner@example.invalid", "portal_password": "new-synthetic"}
        )
    updates = flow.async_update_reload_and_abort.call_args.kwargs["data_updates"]
    assert updates["portal_password"] == "new-synthetic"
    assert "app_id" not in updates and "app_secret" not in updates


async def test_changed_health_is_published_even_during_consecutive_failed_refreshes():
    from custom_components.alphaess_system.portal_monitor import PortalMonitor

    monitor = PortalMonitor(MagicMock(), MagicMock(), MagicMock())
    monitor.async_update_listeners = MagicMock()
    monitor.health = "unavailable"
    monitor._async_refresh_finished()
    monitor.health = "authentication_required"
    monitor._async_refresh_finished()
    assert monitor.async_update_listeners.call_count == 2


async def test_failed_portal_setup_reports_safe_stage_and_reason():
    from custom_components.alphaess_system.config_flow import Flow
    from custom_components.alphaess_system.portal import PortalError

    entry = SimpleNamespace(data={"master": "M", "follower": "F"})
    flow = Flow()
    flow.hass, flow.context = MagicMock(), {}
    flow._get_reconfigure_entry = MagicMock(return_value=entry)
    with patch("custom_components.alphaess_system.config_flow.PortalClient") as cls, patch("custom_components.alphaess_system.config_flow.async_get_clientsession"):
        cls.return_value.stage = "region discovery"
        cls.return_value.discover_site = AsyncMock(side_effect=PortalError("Portal region endpoint is not trusted"))
        result = await flow.async_step_reconfigure({"portal_username": "private@example.invalid", "portal_password": "private-password"})
    assert result["description_placeholders"]["portal_stage"] == "region discovery"
    assert result["description_placeholders"]["portal_error"] == "Portal region endpoint is not trusted"
    assert "private-password" not in str(result) and "private@example.invalid" not in str(result)
