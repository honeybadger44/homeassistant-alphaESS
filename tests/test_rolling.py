from datetime import UTC, datetime

import pytest

from custom_components.alphaess_system.rolling import RollingPower, directional


def sample(at, grid=100, battery=-500):
    return {"observed_at": datetime.fromtimestamp(at, UTC).isoformat(), "grid_w": grid, "battery_w": battery}


def test_import_export_split_before_averaging_does_not_cancel():
    obj = RollingPower(started_at=0)
    for i in range(15):
        obj.add(sample(i * 60, grid=1000 if i % 2 == 0 else -1000), now=i * 60)
    assert obj.summary("grid_import", now=840)["mean"] == pytest.approx(8000 / 15)
    assert obj.summary("grid_export", now=840)["mean"] == pytest.approx(7000 / 15)
    assert directional(0) == (0, 0)
    assert directional(None) == (None, None)


def test_cached_duplicates_and_extra_reads_do_not_inflate_sample_count():
    obj = RollingPower(started_at=0)
    for _ in range(20):
        obj.add(sample(60), now=60)
    obj.add(sample(65, grid=200), now=65)
    assert obj.summary("grid_import", now=65)["sample_count"] == 1
    assert obj.summary("grid_import", now=65)["quality"] == "warming_up"


def test_missing_values_are_not_zero_but_measured_zero_counts():
    obj = RollingPower(started_at=0)
    for i in range(15):
        if i in (3, 6):
            continue
        obj.add(sample(i * 60, grid=0 if i == 0 else 130), now=i * 60)
    result = obj.summary("grid_import", now=840)
    assert result["sample_count"] == 13
    assert result["mean"] == pytest.approx(12 * 130 / 13)
    assert result["quality"] == "ready"


def test_stale_and_insufficient_windows_are_unavailable():
    obj = RollingPower(started_at=0)
    for i in range(15):
        obj.add(sample(i * 60), now=i * 60)
    assert obj.summary("battery", now=970)["quality"] == "stale"
    assert obj.summary("battery", now=970)["mean"] is None
    assert obj.summary("battery", now=1800)["sample_count"] == 0


def test_reading_count_alone_cannot_bypass_required_time_span():
    obj = RollingPower(started_at=0)
    for i in range(12):
        obj.add(sample(i * 60), now=i * 60)
    result = obj.summary("battery", now=660)
    assert result["sample_count"] == 12 and result["mean"] is None


def test_bad_future_and_out_of_order_observations_are_ignored_per_metric():
    obj = RollingPower(started_at=0)
    obj.add(sample(120, grid=100), now=120)
    obj.add(sample(60, grid=100), now=120)
    obj.add(sample(240, grid=100), now=120)
    obj.add(sample(180, grid=float("nan"), battery=0), now=180)
    assert obj.summary("grid_import", now=180)["sample_count"] == 1
    assert obj.summary("battery", now=180)["sample_count"] == 2


def test_restart_has_no_invented_history():
    assert RollingPower(started_at=1000).summary("battery", now=1000)["quality"] == "warming_up"


def test_duplicate_observation_does_not_replace_value():
    obj = RollingPower(started_at=0)
    for i in range(15):
        obj.add(sample(i * 60, grid=100), now=i * 60)
    obj.add(sample(840, grid=9999), now=850)
    assert obj.summary("grid_import", now=850)["mean"] == 100


def test_dispatch_supports_seven_minutes_without_rounding():
    from custom_components.alphaess_system.dispatch import build_request
    from custom_components.alphaess_system.number import INPUTS

    assert build_request("charge", 500, 7, 90)["duration"] == 7
    assert INPUTS["duration"][2:] == (1, 720, 1)


async def test_entity_local_timer_expires_mean_without_polling_cloud():
    from datetime import timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock, patch

    from custom_components.alphaess_system.sensor import RollingReading

    monitor = MagicMock()
    monitor.entry = SimpleNamespace(data={"master": "M", "follower": "F"})
    obj = RollingReading(SimpleNamespace(portal=monitor), "battery", "Net Battery Power")
    obj.hass = MagicMock()
    obj.async_on_remove = MagicMock()
    obj.async_write_ha_state = MagicMock()
    with (
        patch("custom_components.alphaess_system.sensor.SystemEntity.async_added_to_hass", new_callable=AsyncMock),
        patch("custom_components.alphaess_system.sensor.async_track_time_interval") as timer,
    ):
        await obj.async_added_to_hass()
    assert timer.call_args.args[2] == timedelta(seconds=30)
    timer.call_args.args[1](None)
    obj.async_write_ha_state.assert_called_once()
    monitor.async_request_refresh.assert_not_called()
    obj.async_on_remove.assert_called_once()
