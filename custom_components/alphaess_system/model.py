"""Units, aggregation and periodic windows, without HA or network side effects."""

import math
from datetime import UTC, timedelta

DOMAIN = "alphaess_system"
ROLES = ("master", "follower")
ENERGY = {
    "daily_solar": "epv",
    "daily_import": "eInput",
    "daily_export": "eOutput",
    "daily_charge": "eCharge",
    "daily_discharge": "eDischarge",
    "daily_grid_charge": "eGridCharge",
}


def numeric(value):
    """Never interpret missing, booleans or nonfinite values as measurements."""
    return value if type(value) in (int, float) and math.isfinite(value) else None


def complete_sum(values):
    return sum(values) if all(v is not None for v in values) else None


def aggregate(units, capacities, scope, today):
    powers = {role: units.get(role, {}).get("power", {}) for role in ROLES}
    caps = [numeric(capacities.get(role)) for role in ROLES]
    capacity = complete_sum(caps)
    if any(c is None or c <= 0 for c in caps):
        capacity = None
    socs = [numeric(powers[role].get("soc")) for role in ROLES]
    soc = None
    if capacity and all(s is not None and 0 <= s <= 100 for s in socs):
        soc = sum(s * c for s, c in zip(socs, caps)) / capacity
    result = {
        "soc": soc,
        "capacity": capacity,
        "battery_power": complete_sum([numeric(powers[r].get("pbat")) for r in ROLES]),
    }
    for name, field in (("grid_power", "pgrid"), ("home_power", "pload"), ("solar_power", "ppv")):
        values = [numeric(powers[r].get(field)) for r in ROLES]
        result[name] = complete_sum(values) if scope == "sum" else values[0]
    for name, field in ENERGY.items():
        values = []
        for role in ROLES:
            unit = units.get(role, {})
            energy = unit.get("energy", {})
            day = energy.get("theDate") or unit.get("day")
            value = numeric(energy.get(field)) if day == today else None
            values.append(value if value is not None and value >= 0 else None)
        result[name] = complete_sum(values) if scope == "sum" else values[0]
    return result


def build_schedule(serial, action, power, duration, soc, now):
    """Next quarter-hour window; explicit disabled opposite period, no fillers."""
    if action not in ("charge", "discharge"):
        raise ValueError("Choose charge or discharge")
    if type(power) is not int or not 1 <= power <= 5000:
        raise ValueError("Power must be whole watts, 1–5000 W (software test cap)")
    if type(duration) is not int or not 15 <= duration <= 720 or duration % 15:
        raise ValueError("Duration must be 15–720 minutes in 15-minute steps")
    if numeric(soc) is None or not 10 <= soc <= 100:
        raise ValueError("Target SOC must be 10–100%")
    if now.tzinfo is None:
        raise ValueError("A timezone-aware local time is required")
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=15 - now.minute % 15)
    end = start + timedelta(minutes=duration)
    # A UTC-offset change makes local wall-clock duration ambiguous. Refuse
    # such windows rather than sending a different duration to the inverter.
    if start.utcoffset() != end.utcoffset():
        raise ValueError("Window crosses a daylight-saving change; choose a shorter duration")
    active = {
        "beginTime": start.strftime("%H:%M"),
        "endTime": end.strftime("%H:%M"),
        "chargePower": power,
        "chargeLimit": soc,
    }
    other_end = end + timedelta(minutes=15)
    for value in (start, end, other_end):
        real = value.astimezone(UTC).astimezone(value.tzinfo)
        if (
            real.replace(tzinfo=None) != value.replace(tzinfo=None)
            or value.replace(fold=0).utcoffset() != value.replace(fold=1).utcoffset()
        ):
            raise ValueError("Window contains an ambiguous or nonexistent daylight-saving time")
    if end.utcoffset() != other_end.utcoffset():
        raise ValueError("Window crosses a daylight-saving change")
    inactive = {
        "beginTime": end.strftime("%H:%M"),
        "endTime": other_end.strftime("%H:%M"),
        "chargePower": power,
        "chargeLimit": 10 if action == "charge" else 100,
    }
    payload = {
        "sysSn": serial,
        "executeCycleType": 0,
        "gridChargeCycle": int(action == "charge"),
        "ctrDisCycle": int(action == "discharge"),
        "chargeTimeList": [active if action == "charge" else inactive],
        "dischargeTimeList": [active if action == "discharge" else inactive],
    }
    return {"start": start, "end": end, "payload": payload}
