from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.alphaess_system.grid import GridCoordinator, phase_grid
from custom_components.alphaess_system.rolling import directional


def test_net_phases_before_thresholds_using_actual_live_samples():
    first = phase_grid({"pgrid": 10, "pgridDetail": {"pmeterL1": -3759, "pmeterL2": 359, "pmeterL3": 3410}})
    assert first["grid_w"] == 10 and directional(first["grid_w"]) == (10, 0)
    second = phase_grid({"pgrid": -8, "pgridDetail": {"pmeterL1": -3746, "pmeterL2": 346, "pmeterL3": 3392}})
    assert second["grid_w"] == -8 and directional(second["grid_w"]) == (0, 8)
    assert second["phase_l1_w"] == -3746 and second["reported_net_difference_w"] == 0


@pytest.mark.parametrize(
    "detail",
    [
        {"pmeterL1": -100},
        {"pmeterL1": -100, "pmeterL2": 0, "pmeterL3": None},
        {"pmeterL1": False, "pmeterL2": 0, "pmeterL3": 0},
    ],
)
def test_missing_invalid_phase_is_not_silently_zero(detail):
    with pytest.raises(ValueError):
        phase_grid({"pgridDetail": detail})


async def test_only_master_is_read_and_rolling_uses_net_not_gross_phase_export():
    entry = MagicMock()
    entry.data = {"master": "M", "follower": "F"}
    client = SimpleNamespace(
        blocked=False,
        call=AsyncMock(
            return_value={"data": {"pgrid": 10, "pgridDetail": {"pmeterL1": -3759, "pmeterL2": 359, "pmeterL3": 3410}}}
        ),
    )
    obj = GridCoordinator(MagicMock(), entry, client)
    data = await obj._async_update_data()
    client.call.assert_awaited_once_with("getLastPowerData", {"sysSn": "M"})
    assert data["grid_w"] == 10
    assert data["timestamp_basis"] == "retrieved_at"
    assert obj.rolling.summary("grid_export")["mean"] == 0
    assert obj.rolling.summary("grid_import")["mean"] == 10


async def test_bad_grid_read_is_unavailable_not_a_zero_sample():
    from homeassistant.helpers.update_coordinator import UpdateFailed

    client = SimpleNamespace(blocked=False, call=AsyncMock(return_value={"data": {}}))
    entry = MagicMock()
    entry.data = {"master": "M"}
    obj = GridCoordinator(MagicMock(), entry, client)
    with pytest.raises(UpdateFailed):
        await obj._async_update_data()
    assert obj.rolling.summary("grid_import")["sample_count"] == 0
