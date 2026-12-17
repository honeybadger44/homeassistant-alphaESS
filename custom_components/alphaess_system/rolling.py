"""Observation-based rolling power; no interpolation, energy integration or I/O."""

import math
import time
from datetime import UTC, datetime

WINDOW = 900
MIN_SAMPLES = 12
MIN_SPAN = 720
MAX_AGE = 120


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def directional(grid):
    """Portal sign is positive import, negative export; both are positive W."""
    value = number(grid)
    return (max(value, 0), max(-value, 0)) if value is not None else (None, None)


class RollingPower:
    def __init__(self, *, started_at=None):
        self.started_at = time.time() if started_at is None else started_at
        self.values = {key: {} for key in ("battery", "grid_import", "grid_export")}
        self.latest_seen = {}

    def _prune(self, now):
        for values in self.values.values():
            for bucket, (observed, _) in list(values.items()):
                if observed <= now - WINDOW:
                    del values[bucket]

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
        if not now - WINDOW < at <= now:
            return
        imported, exported = directional(snapshot.get("grid_w"))
        values = {"battery": number(snapshot.get("battery_w")), "grid_import": imported, "grid_export": exported}
        for key, value in values.items():
            if value is None or at <= self.latest_seen.get(key, float("-inf")):
                continue
            self.latest_seen[key] = at
            # The newest valid sample in a UTC minute represents that minute.
            self.values[key][int(at // 60)] = (at, value)

    def summary(self, key, *, now=None):
        now = time.time() if now is None else now
        self._prune(now)
        samples = sorted(self.values[key].values())
        count = len(samples)
        span = samples[-1][0] - samples[0][0] if samples else 0
        age = now - samples[-1][0] if samples else None
        if age is not None and age > MAX_AGE:
            quality = "stale"
        elif count >= MIN_SAMPLES and span >= MIN_SPAN:
            quality = "ready"
        else:
            quality = "warming_up" if now - self.started_at < WINDOW else "insufficient_data"
        return {
            "mean": sum(value for _, value in samples) / count if quality == "ready" else None,
            "quality": quality,
            "sample_count": count,
            "sample_coverage_percent": round(min(count / 15, 1) * 100, 1),
            "window_span_seconds": round(span, 1),
            "newest_age_seconds": round(age, 1) if age is not None else None,
            "oldest_observed_at": datetime.fromtimestamp(samples[0][0], UTC).isoformat() if samples else None,
            "newest_observed_at": datetime.fromtimestamp(samples[-1][0], UTC).isoformat() if samples else None,
            "window_minutes": 15,
            "minimum_samples": MIN_SAMPLES,
            "minimum_span_seconds": MIN_SPAN,
        }
