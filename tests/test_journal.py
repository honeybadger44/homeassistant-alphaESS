from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from custom_components.alphaess_system import journal
from custom_components.alphaess_system.model import build_schedule


def test_atomic_journal_survives_replacement_failure(tmp_path):
    path = tmp_path / "state.json"
    journal.save(path, {"phase": "idle"})
    with patch("os.replace", side_effect=OSError("disk failure")), pytest.raises(OSError):
        journal.save(path, {"phase": "start_attempted"})
    assert journal.load(path) == {"phase": "idle"}
    assert len(list(tmp_path.iterdir())) == 1


def test_corrupt_journal_does_not_become_an_idle_controller(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"phase":"accepted"}')
    with pytest.raises((ValueError, KeyError)):
        journal.load(path)


def test_daylight_saving_nonexistent_window_is_rejected():
    from zoneinfo import ZoneInfo

    now = datetime(2027, 10, 3, 1, 55, tzinfo=ZoneInfo("Australia/Adelaide"))
    with pytest.raises(ValueError):
        build_schedule("M", "charge", 500, 15, 90, now)


async def test_ambiguous_start_blocks_new_start_and_is_not_repeated():
    from test_control import controller

    from custom_components.alphaess_system.api import ApiError

    obj, client, _ = controller()
    client.fail = ApiError("timeout", unknown=True)
    with pytest.raises(ApiError):
        await obj.start("charge", 500, 15, 90, datetime.now(UTC))
    with pytest.raises(ValueError):
        await obj.start("charge", 500, 15, 90, datetime.now(UTC))
    assert len(client.calls) == 1
