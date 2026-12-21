from datetime import UTC, datetime

import pytest

from custom_components.alphaess_system.rolling import RollingPower, directional


def sample(at, grid=100, battery=-500):
    return {"observed_at": datetime.fromtimestamp(at, UTC).isoformat(), "grid_w": grid, "battery_w": battery}


def test_import_export_split_before_averaging_does_not_cancel():
    obj = RollingPower()
    for i in range(15):
        obj.add(sample(i * 60, grid=1000 if i % 2 == 0 else -1000), now=i * 60)
    assert obj.summary("grid_import", now=840)["mean"] == pytest.approx(8000 / 15)
    assert obj.summary("grid_export", now=840)["mean"] == pytest.approx(7000 / 15)
    assert directional(0) == (0, 0)
    assert directional(None) == (None, None)


def test_cached_duplicates_count_once_and_distinct_valid_readings_count():
    obj = RollingPower()
    for _ in range(20):
        obj.add(sample(60), now=60)
    obj.add(sample(65, grid=200), now=65)
    assert obj.summary("grid_import", now=65)["sample_count"] == 2
    assert obj.summary("grid_import", now=65)["mean"] == 150


def test_missing_values_are_not_zero_but_measured_zero_counts():
    obj = RollingPower()
    for i in range(15):
        if i in (3, 6):
            continue
        obj.add(sample(i * 60, grid=0 if i == 0 else 130), now=i * 60)
    result = obj.summary("grid_import", now=840)
    assert result["sample_count"] == 13
    assert result["mean"] == pytest.approx(12 * 130 / 13)
    assert result["quality"] == "ready"


def test_stale_samples_still_contribute_until_they_leave_the_window():
    obj = RollingPower()
    for i in range(15):
        obj.add(sample(i * 60), now=i * 60)
    assert obj.summary("battery", now=970)["quality"] == "ready"
    assert obj.summary("battery", now=970)["mean"] == -500
    assert obj.summary("battery", now=1800)["sample_count"] == 0
    assert obj.summary("battery", now=1800)["mean"] is None


def test_average_is_available_without_minimum_sample_count_or_span():
    obj = RollingPower()
    for i in range(12):
        obj.add(sample(i * 60), now=i * 60)
    result = obj.summary("battery", now=660)
    assert result["sample_count"] == 12 and result["mean"] == -500


def test_valid_out_of_order_readings_count_but_invalid_and_future_do_not():
    obj = RollingPower()
    obj.add(sample(120, grid=100), now=120)
    obj.add(sample(60, grid=100), now=120)
    obj.add(sample(240, grid=100), now=120)
    obj.add(sample(180, grid=float("nan"), battery=0), now=180)
    assert obj.summary("grid_import", now=180)["sample_count"] == 2
    assert obj.summary("battery", now=180)["sample_count"] == 3


def test_restart_has_no_invented_history():
    assert RollingPower().summary("battery", now=1000)["quality"] == "no_data"


def test_one_reading_immediately_produces_an_average_including_measured_zero():
    obj = RollingPower()
    obj.add(sample(1000, grid=0, battery=-1390), now=1000)
    assert obj.summary("battery", now=1000)["mean"] == -1390
    assert obj.summary("grid_import", now=1000)["mean"] == 0
    assert obj.summary("grid_export", now=1000)["mean"] == 0


def test_small_clock_difference_does_not_discard_every_reading():
    obj = RollingPower()
    obj.add(sample(1005), now=1000)
    assert obj.summary("battery", now=1000)["mean"] == -500
    assert obj.summary("battery", now=1000)["newest_age_seconds"] == 0


def test_duplicate_observation_does_not_replace_value():
    obj = RollingPower()
    for i in range(15):
        obj.add(sample(i * 60, grid=100), now=i * 60)
    obj.add(sample(840, grid=9999), now=850)
    assert obj.summary("grid_import", now=850)["mean"] == 100


def test_dispatch_supports_seven_minutes_without_rounding():
    from custom_components.alphaess_system.dispatch import build_request
    from custom_components.alphaess_system.number import INPUTS

    assert build_request("charge", 500, 7, 90)["duration"] == 7
    assert INPUTS["duration"][2:] == (1, 720, 1)


@pytest.mark.parametrize("metric", ["battery", "grid_import", "grid_export"])
async def test_entity_local_timer_runs_on_loop_without_polling_cloud(metric):
    from datetime import timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock, patch

    from homeassistant.core import HassJob, HassJobType

    from custom_components.alphaess_system.sensor import RollingReading

    monitor = MagicMock()
    monitor.entry = SimpleNamespace(data={"master": "M", "follower": "F"})
    obj = RollingReading(SimpleNamespace(portal=monitor, grid=monitor), metric, "Power")
    obj.hass = MagicMock()
    obj.async_on_remove = MagicMock()
    obj.async_write_ha_state = MagicMock()
    with (
        patch("custom_components.alphaess_system.sensor.SystemEntity.async_added_to_hass", new_callable=AsyncMock),
        patch("custom_components.alphaess_system.sensor.async_track_time_interval") as timer,
    ):
        await obj.async_added_to_hass()
    assert timer.call_args.args[2] == timedelta(seconds=30)
    # HA schedules undecorated synchronous functions in its executor. Calling
    # async_write_ha_state there raises a thread-safety error on every tick.
    assert HassJob(timer.call_args.args[1]).job_type is HassJobType.Callback
    timer.call_args.args[1](None)
    obj.async_write_ha_state.assert_called_once()
    monitor.async_request_refresh.assert_not_called()
    obj.async_on_remove.assert_called_once_with(timer.return_value)
