"""Atomic nonsecret action journal; disk errors propagate before network writes."""

import json
import os
import tempfile
from pathlib import Path


def load(filename):
    path = Path(filename)
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("phase") not in (
        "idle",
        "start_attempted",
        "accepted",
        "stop_attempted",
        "stop_pending",
        "start_rejected",
        "external_change",
    ):
        raise ValueError("Invalid action journal; inspect it before enabling control")
    if value["phase"] != "idle":
        from datetime import datetime, timedelta

        from .model import build_schedule

        for key in ("start", "end"):
            parsed = datetime.fromisoformat(value[key])
            if parsed.tzinfo is None:
                raise ValueError("Journal timestamp has no timezone")
        if not isinstance(value.get("payload"), dict) or value.get("action") not in ("charge", "discharge"):
            raise ValueError("Invalid action journal")
        payload = value["payload"]
        start, end = (datetime.fromisoformat(value[k]) for k in ("start", "end"))
        duration = (end - start).total_seconds() / 60
        if not duration.is_integer():
            raise ValueError("Invalid journal duration")
        side = "chargeTimeList" if value["action"] == "charge" else "dischargeTimeList"
        expected = build_schedule(
            payload["sysSn"],
            value["action"],
            payload[side][0]["chargePower"],
            int(duration),
            value["target_soc"],
            start - timedelta(seconds=1),
        )
        if expected["payload"] != payload:
            raise ValueError("Journal schedule is inconsistent with the saved action")
    return value


def save(filename, record):
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=path.name + ".", delete=False
        ) as stream:
            temporary = stream.name
            json.dump(record, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if hasattr(os, "O_DIRECTORY"):
            fd = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)
