"""Immediate dispatch lifecycle; mocked portal, never physical commands."""

from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.alphaess_system.dispatch import Controller, build_request
from custom_components.alphaess_system.portal import PortalError


def snapshot(now=1000, active=False, action="Charge", source="IMMEDIATE_CHARGE", mode="SelfConsumption"):
    return {
        "observed_at": datetime.fromtimestamp(now, UTC).isoformat(),
        "soc": 50,
        "dispatching": active,
        "dispatch_action": action if active else None,
        "dispatch_source": source if active else None,
        "dispatch_power_limit_kw": 0.5 if active else None,
        "battery_w": -480 if action == "Charge" else 480,
        "working_mode": mode,
    }


def controller(states=None, record=None):
    now, saved = [1000.0], []
    monitor = SimpleNamespace(
        site_id="home",
        client=SimpleNamespace(send_control=AsyncMock()),
        async_control_snapshot=AsyncMock(side_effect=states or [snapshot(), snapshot(1001, True)]),
        last_update_success=True,
        data=snapshot(),
        health="connected",
    )

    async def persist(record):
        saved.append(deepcopy(record))

    return Controller(monitor, persist, record=record, clock=lambda: now[0]), monitor, now, saved


@pytest.mark.parametrize("action,strategy", [("charge", "Charge"), ("discharge", "Discharge")])
def test_exact_immediate_payload_and_no_quarter_hour(action, strategy):
    assert build_request(action, 500, 5, 90) == {"strategy": strategy, "power": 500, "duration": 5, "targetSoc": 90}


@pytest.mark.parametrize("action", ["charge", "discharge"])
def test_portal_dispatch_supports_combined_ten_kw_system(action):
    assert build_request(action, 10000, 15, 80)["power"] == 10000
    with pytest.raises(ValueError):
        build_request(action, 10001, 15, 80)

def test_portal_service_and_local_inputs_expose_same_ten_kw_limit():
    from unittest.mock import MagicMock

    import voluptuous as vol

    from custom_components.alphaess_system.actions import register
    from custom_components.alphaess_system.number import INPUTS

    hass = MagicMock()
    hass.services.has_service.return_value = False
    register(hass)
    for call in hass.services.async_register.call_args_list:
        if call.args[1] not in ("charge", "discharge", "preview"):
            continue
        values = {"power": 10000, "duration": 15, "target_soc": 80}
        if call.args[1] == "preview":
            values["action"] = "charge"
        assert call.kwargs["schema"](values)["power"] == 10000
        with pytest.raises(vol.Invalid):
            call.kwargs["schema"]({**values, "power": 10001})
    assert INPUTS["charge_power"][3] == 10000
    assert INPUTS["discharge_power"][3] == 10000


@pytest.mark.parametrize(
    "power,duration,soc",
    [(True, 5, 90), (0, 5, 90), (500, 0, 90), (500, 5.5, 90), (500, 5, 101), (float("nan"), 5, 90)],
)
def test_invalid_inputs_rejected_before_any_request(power, duration, soc):
    with pytest.raises(ValueError):
        build_request("charge", power, duration, soc)


async def test_acceptance_is_verified_by_dispatch_metadata_and_intent_precedes_post():
    obj, monitor, _, saved = controller()

    async def send(site, payload):
        assert saved[-1]["phase"] == "submitting"
        assert site == "home" and payload == build_request("charge", 500, 5, 90)

    monitor.client.send_control.side_effect = send
    await obj.start("charge", 500, 5, 90)
    assert obj.state == "charging" and obj.execution_confirmed
    assert obj.record["end"] == 1300
    assert obj.record["mode_before"] == "SelfConsumption"


async def test_http_acceptance_does_not_claim_activation_from_old_status():
    obj, _, _, _ = controller([snapshot(), snapshot(999)])
    await obj.start("charge", 500, 5, 90)
    assert obj.state == "awaiting_confirmation" and not obj.execution_confirmed


async def test_start_does_not_replace_external_dispatch():
    obj, monitor, _, _ = controller([snapshot(active=True, source="VPP")])
    with pytest.raises(ValueError, match="dispatch"):
        await obj.start("charge", 500, 5, 90)
    monitor.client.send_control.assert_not_awaited()


async def test_start_rejects_stale_status_and_already_reached_target():
    obj, monitor, _, _ = controller([snapshot(100)])
    with pytest.raises(ValueError, match="fresh"):
        await obj.start("charge", 500, 5, 90)
    monitor.client.send_control.assert_not_awaited()
    obj, monitor, _, _ = controller([snapshot()])
    with pytest.raises(ValueError, match="target"):
        await obj.start("discharge", 500, 5, 60)
    monitor.client.send_control.assert_not_awaited()


async def test_timeout_never_retries_and_reconciles_on_next_observation():
    obj, monitor, _, _ = controller()
    monitor.client.send_control.side_effect = PortalError("Portal connection unavailable", unknown=True)
    with pytest.raises(PortalError):
        await obj.start("charge", 500, 5, 90)
    assert obj.state == "uncertain"
    assert monitor.client.send_control.await_count == 1
    await obj.observe(snapshot(1001, True))
    assert obj.state == "charging" and monitor.client.send_control.await_count == 1


async def test_stop_only_sends_standby_and_confirms_inactive_state():
    obj, monitor, _, _ = controller([snapshot(active=True), snapshot(1001)])
    await obj.stop()
    monitor.client.send_control.assert_awaited_once_with("home", {"strategy": "Standby"})
    assert obj.state == "idle"


async def test_stop_does_not_release_vpp_dispatch():
    obj, monitor, _, _ = controller([snapshot(active=True, source="VPP")])
    with pytest.raises(ValueError, match="immediate"):
        await obj.stop()
    monitor.client.send_control.assert_not_awaited()


async def test_unconfirmed_stop_is_not_reported_as_stopped():
    obj, _, _, _ = controller([snapshot(active=True), snapshot(1001, True)])
    await obj.stop()
    assert obj.state == "stopping"


async def test_restart_reconciles_without_replaying_commands():
    obj, monitor, _, _ = controller(
        record={
            "phase": "awaiting_confirmation",
            "action": "charge",
            "power": 500,
            "duration": 5,
            "target_soc": 90,
            "start": 1000,
            "end": 1300,
            "mode_before": "SelfConsumption",
        }
    )
    await obj.observe(snapshot(1001, True))
    assert obj.state == "charging"
    monitor.client.send_control.assert_not_awaited()


async def test_expiry_requires_observed_release_and_checks_mode():
    obj, monitor, now, _ = controller()
    await obj.start("charge", 500, 5, 90)
    now[0] = 1400
    await obj.observe(snapshot(1400, True))
    assert obj.state == "overdue"
    await obj.observe(snapshot(1401, mode="TimeBasedControl"))
    assert obj.state == "mode_changed"
    assert monitor.client.send_control.await_count == 1


async def test_storage_failure_prevents_start_and_concurrent_calls_are_refused():
    obj, monitor, _, _ = controller()
    obj.persist = AsyncMock(side_effect=OSError("disk"))
    with pytest.raises(PortalError, match="saved"):
        await obj.start("charge", 500, 5, 90)
    monitor.client.send_control.assert_not_awaited()
    async with obj.lock:
        with pytest.raises(ValueError, match="progress"):
            await obj.start("charge", 500, 5, 90)


async def test_stop_does_not_confirm_release_from_observation_before_stop():
    obj, monitor, now, _ = controller()
    await obj.start("charge", 500, 5, 90)
    now[0] = 1100
    monitor.async_control_snapshot.side_effect = [snapshot(1100, True), snapshot(1050)]
    await obj.stop()
    assert obj.state == "stopping"
    await obj.observe(snapshot(1101))
    assert obj.state == "idle"


async def test_control_status_cannot_remain_confirmed_after_status_goes_stale():
    obj, _, now, _ = controller()
    await obj.start("charge", 500, 5, 90)
    now[0] = 1250
    assert not obj.execution_confirmed
    assert obj.state == "uncertain"


def test_buttons_can_request_fresh_preflight_between_idle_polls():
    obj, _, now, _ = controller()
    now[0] = 1250
    assert obj.can_start  # Start itself always obtains and validates a fresh snapshot.


async def test_timed_out_stop_can_be_confirmed_by_later_fresh_inactive_status():
    obj, monitor, now, _ = controller()
    await obj.start("charge", 500, 5, 90)
    now[0] = 1010
    monitor.async_control_snapshot.side_effect = [snapshot(1010, True)]
    monitor.client.send_control.side_effect = PortalError("Portal connection unavailable", unknown=True)
    with pytest.raises(PortalError):
        await obj.stop()
    await obj.observe(snapshot(1011))
    assert obj.state == "idle"
