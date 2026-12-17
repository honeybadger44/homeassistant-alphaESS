from datetime import UTC, datetime, timedelta

import pytest

from custom_components.alphaess_system.control import Controller


class FakeClient:
    def __init__(self):
        self.calls = []
        self.fail = None
        self.remote = None

    async def call(self, endpoint, params, **kwargs):
        self.calls.append((endpoint, params))
        if self.fail:
            raise self.fail
        if endpoint == "getTimeChargeBySn":
            return {"code": 200, "data": self.remote}
        self.remote = params.copy()
        return {"code": 200, "data": None}


def controller():
    client = FakeClient()
    saved = []

    async def persist(record):
        saved.append(record.copy())

    obj = Controller(client, "MASTER", persist)
    return obj, client, saved


async def test_start_is_master_only_and_journal_precedes_write():
    obj, client, saved = controller()
    await obj.start("charge", 500, 15, 90, datetime.now(UTC))
    assert saved[0]["phase"] == "start_attempted"
    assert client.calls[0][1]["sysSn"] == "MASTER"
    assert obj.state == "scheduled"
    assert obj.record["phase"] == "accepted"


async def test_disk_failure_prevents_command():
    obj, client, _ = controller()

    async def bad_save(record):
        raise OSError("disk failure")

    obj.persist = bad_save
    with pytest.raises(OSError):
        await obj.start("charge", 500, 15, 90, datetime.now(UTC))
    assert client.calls == []


async def test_cancel_sends_explicit_both_off_with_same_periods():
    obj, client, saved = controller()
    await obj.start("discharge", 500, 15, 10, datetime.now(UTC))
    await obj.cancel()
    assert saved[-2]["phase"] == "stop_attempted"
    assert client.calls[-1][1]["gridChargeCycle"] == 0
    assert client.calls[-1][1]["ctrDisCycle"] == 0
    assert obj.state == "idle"


async def test_expiry_and_restart_recovery_do_not_repeat_ambiguous_stop():
    obj, client, _ = controller()
    now = datetime.now(UTC)
    await obj.start("charge", 500, 15, 90, now)
    old_record = obj.record.copy()
    restored = Controller(client, "MASTER", obj.persist, old_record)
    await restored.tick(now + timedelta(hours=2), 50)
    assert restored.state == "idle"
    count = len(client.calls)
    stopped_attempt = {**old_record, "phase": "stop_attempted"}
    unknown = Controller(client, "MASTER", obj.persist, stopped_attempt)
    await unknown.tick(now + timedelta(hours=3), 95)
    assert unknown.state == "unknown"
    assert len(client.calls) == count


async def test_cutoff_before_start_does_not_cancel_and_second_start_is_refused():
    obj, client, _ = controller()
    now = datetime.now(UTC)
    await obj.start("charge", 500, 15, 90, now)
    await obj.tick(now, 95)
    assert len(client.calls) == 1
    with pytest.raises(ValueError):
        await obj.start("discharge", 500, 15, 10, now)


async def test_cutoff_uses_requested_side_and_stops_after_window_begins():
    obj, client, _ = controller()
    await obj.start("discharge", 500, 15, 20, datetime.now(UTC))
    await obj.tick(datetime.fromisoformat(obj.record["start"]) + timedelta(minutes=1), 19)
    assert obj.state == "idle" and len(client.calls) == 3


async def test_cleanup_does_not_overwrite_a_new_external_schedule():
    obj, client, _ = controller()
    await obj.start("charge", 500, 15, 90, datetime.now(UTC))
    client.remote = {
        **client.remote,
        "chargeTimeList": [{"beginTime": "01:00", "endTime": "02:00", "chargePower": 1000, "chargeLimit": 90}],
    }
    with pytest.raises(ValueError, match="changed"):
        await obj.cancel()
    assert len([c for c in client.calls if c[0] == "setTimeChargeBySn"]) == 1
    assert obj.state == "external_change"
