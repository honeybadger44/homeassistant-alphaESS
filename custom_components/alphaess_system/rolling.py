"""Observation-based rolling power; no interpolation, energy integration or I/O."""

import math
import time
from datetime import UTC, datetime

WINDOW = 900


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def directional(grid):
    """Portal sign is positive import, negative export; both are positive W."""
    value = number(grid)
    return (max(value, 0), max(-value, 0)) if value is not None else (None, None)


class RollingPower:
    def __init__(self):
        self.values = {key: {} for key in ("battery", "grid_import", "grid_export")}

    def _prune(self, now):
        for values in self.values.values():
            for observed in list(values):
                if observed <= now - WINDOW:
                    del values[observed]

    def add(self, snapshot, *, now=None):
        now = time.time() if now is None else now
        self._prune(now)
        try:
            observed = datetime.fromisoformat(snapshot.get("observed_at", ""))
            if observed.tzinfo is None:
                return
            at = observed.timestamp()
        except (TypeError, ValueError, OverflowError):
            return
        # Same small clock-skew allowance as the latest-reading entities.
        if not now - WINDOW < at <= now + 30:
            return
        imported, exported = directional(snapshot.get("grid_w"))
        values = {"battery": number(snapshot.get("battery_w")), "grid_import": imported, "grid_export": exported}
        for key, value in values.items():
            if value is not None:
                self.values[key].setdefault(at, value)

    def summary(self, key, *, now=None):
        now = time.time() if now is None else now
        self._prune(now)
        samples = sorted(self.values[key].items())
        count = len(samples)
        span = samples[-1][0] - samples[0][0] if samples else 0
        age = max(0, now - samples[-1][0]) if samples else None
        quality = "ready" if count else "no_data"
        return {
            "mean": sum(value for _, value in samples) / count if count else None,
            "quality": quality,
            "sample_count": count,
            "window_span_seconds": round(span, 1),
            "newest_age_seconds": round(age, 1) if age is not None else None,
            "oldest_observed_at": datetime.fromtimestamp(samples[0][0], UTC).isoformat() if samples else None,
            "newest_observed_at": datetime.fromtimestamp(samples[-1][0], UTC).isoformat() if samples else None,
            "window_minutes": 15,
        }
